"""
SIDEBA — src/storage/database.py
MySQL storage menggunakan SQLAlchemy Core.
Credentials diambil dari .env.

Tables:
  1. sideba_awlr_logs       — Raw data dari API Sirini (per stasiun, per 15 menit)
  2. sideba_prediction_logs — Hasil prediksi ML + status + arrival time
  3. sideba_bmkg_logs       — Data cuaca BMKG (cached per 30 menit)
  4. sideba_retrain_logs    — Histori retraining model
"""

import os
import logging
from datetime import datetime
from typing import Optional
from dotenv import load_dotenv
from sqlalchemy import (
    create_engine, text, MetaData, Table, Column,
    Integer, Float, String, Boolean, DateTime, Text,
    insert, select, desc, and_, func
)

load_dotenv()
logger = logging.getLogger("sideba.db")

# ── Koneksi MySQL ───────────────────────────────────────────────────────────────
DB_HOST   = os.getenv("DB_HOST",     "localhost")
DB_PORT   = os.getenv("DB_PORT",     "3306")
DB_NAME   = os.getenv("DB_DATABASE", "sideba")
DB_USER   = os.getenv("DB_USERNAME", "root")
DB_PASS   = os.getenv("DB_PASSWORD", "")

# PyMySQL driver (pure Python, tidak butuh MySQL client binary)
DB_URL = f"mysql+pymysql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4"


# ── Schema ─────────────────────────────────────────────────────────────────────
metadata = MetaData()

awlr_logs_table = Table(
    "sideba_awlr_logs", metadata,
    Column("id",              Integer,  primary_key=True, autoincrement=True),
    Column("station_id",      Integer,  nullable=False),      # 31=Jasinga, 30=Cikande
    Column("station_name",    String(50),  nullable=False),
    Column("tma",             Float,    nullable=True),        # meter
    Column("debit",           Float,    nullable=True),        # m³/s
    Column("sirini_datetime", String(20), nullable=True),      # dari API
    Column("is_stale",        Boolean,  default=False),
    Column("created_at",      DateTime, default=datetime.utcnow),
)

prediction_logs_table = Table(
    "sideba_prediction_logs", metadata,
    Column("id",               Integer,    primary_key=True, autoincrement=True),
    Column("tma_jasinga",      Float,      nullable=True),
    Column("debit_jasinga",    Float,      nullable=True),
    Column("tma_cikande",      Float,      nullable=True),
    Column("debit_cikande",    Float,      nullable=True),
    Column("rain_jasinga_mm",  Float,      default=0.0),
    Column("rain_cikande_mm",  Float,      default=0.0),
    Column("rain_pasirampo_mm",Float,      default=0.0),
    Column("tma_prediksi",     Float,      nullable=True),    # hasil regresi (meter)
    Column("status",           String(20), nullable=True),    # NORMAL/SIAGA_1/SIAGA_2/WASPADA/AWAS
    Column("confidence",       Float,      nullable=True),    # 0.0–1.0
    Column("arrival_hours",    Float,      nullable=True),
    Column("arrival_text",     String(200),nullable=True),
    Column("sirini_datetime",  String(20), nullable=True),    # waktu data sensor
    Column("created_at",       DateTime,   default=datetime.utcnow),
)

bmkg_logs_table = Table(
    "sideba_bmkg_logs", metadata,
    Column("id",            Integer,     primary_key=True, autoincrement=True),
    Column("adm4",          String(20),  nullable=False),
    Column("location_name", String(50),  nullable=False),
    Column("temperature",   Float,       nullable=True),
    Column("humidity",      Float,       nullable=True),
    Column("rainfall_mm",   Float,       default=0.0),
    Column("wind_speed",    Float,       nullable=True),
    Column("weather_desc",  String(100), nullable=True),
    Column("weather_en",    String(100), nullable=True),
    Column("icon",          String(200), nullable=True),
    Column("local_time",    String(30),  nullable=True),
    Column("created_at",    DateTime,    default=datetime.utcnow),
)

retrain_logs_table = Table(
    "sideba_retrain_logs", metadata,
    Column("id",         Integer,     primary_key=True, autoincrement=True),
    Column("rows_used",  Integer,     nullable=True),
    Column("r2_score",   Float,       nullable=True),
    Column("mae",        Float,       nullable=True),
    Column("accuracy",   Float,       nullable=True),
    Column("f1_score",   Float,       nullable=True),
    Column("status",     String(20),  default="success"),  # success/failed
    Column("notes",      Text,        nullable=True),
    Column("created_at", DateTime,    default=datetime.utcnow),
)


# ── Database Service ────────────────────────────────────────────────────────────
class DatabaseService:
    """Singleton MySQL database service untuk SIDEBA."""

    _instance: Optional["DatabaseService"] = None

    def __init__(self):
        self.engine = create_engine(
            DB_URL,
            pool_pre_ping=True,       # Cek koneksi sebelum query (reconnect otomatis)
            pool_recycle=3600,        # Recycle koneksi tiap 1 jam (hindari MySQL 8h timeout)
            pool_size=5,
            max_overflow=10,
            echo=False,
        )
        metadata.create_all(self.engine)
        logger.info(f"[DB] MySQL ready: {DB_HOST}:{DB_PORT}/{DB_NAME}")

    @classmethod
    def get(cls) -> "DatabaseService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # ── AWLR Logs ─────────────────────────────────────────────────────────────

    def save_awlr(self, station_id: int, station_name: str, data: dict) -> bool:
        """Simpan satu rekaman AWLR. Duplikat (station+datetime sama) diabaikan."""
        if not data or data.get("tma") is None:
            logger.debug(f"[DB] Skip save_awlr — data kosong atau TMA None")
            return False

        with self.engine.connect() as conn:
            existing = conn.execute(
                select(awlr_logs_table.c.id).where(
                    and_(
                        awlr_logs_table.c.station_id == station_id,
                        awlr_logs_table.c.sirini_datetime == data.get("datetime"),
                    )
                )
            ).fetchone()

            if existing:
                logger.debug(f"[DB] Duplikat AWLR {station_id} @ {data.get('datetime')} — skip.")
                return False

            conn.execute(insert(awlr_logs_table).values(
                station_id      = station_id,
                station_name    = station_name,
                tma             = data.get("tma"),
                debit           = data.get("debit"),
                sirini_datetime = data.get("datetime"),
                is_stale        = bool(data.get("is_stale", False)),
                created_at      = datetime.utcnow(),
            ))
            conn.commit()
        return True

    def get_awlr_history(self, station_id: int, limit: int = 96) -> list[dict]:
        """Ambil N rekaman AWLR terbaru, terurut lama→baru."""
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(awlr_logs_table)
                .where(awlr_logs_table.c.station_id == station_id)
                .order_by(desc(awlr_logs_table.c.id))
                .limit(limit)
            ).fetchall()
        result = [dict(r._mapping) for r in rows]
        result.reverse()
        return result

    def count_awlr_since(self, since_dt: datetime) -> int:
        """Jumlah baris AWLR baru sejak datetime tertentu (untuk trigger retrain)."""
        with self.engine.connect() as conn:
            return conn.execute(
                select(func.count()).select_from(awlr_logs_table).where(
                    awlr_logs_table.c.created_at > since_dt
                )
            ).scalar() or 0

    # ── Prediction Logs ───────────────────────────────────────────────────────

    def save_prediction(self, payload: dict) -> int:
        """Simpan satu hasil prediksi. Return ID row baru."""
        with self.engine.connect() as conn:
            result = conn.execute(
                insert(prediction_logs_table).values(
                    tma_jasinga       = payload.get("tma_jasinga"),
                    debit_jasinga     = payload.get("debit_jasinga"),
                    tma_cikande       = payload.get("tma_cikande"),
                    debit_cikande     = payload.get("debit_cikande"),
                    rain_jasinga_mm   = payload.get("rain_jasinga_mm", 0.0),
                    rain_cikande_mm   = payload.get("rain_cikande_mm", 0.0),
                    rain_pasirampo_mm = payload.get("rain_pasirampo_mm", 0.0),
                    tma_prediksi      = payload.get("tma_prediksi"),
                    status            = payload.get("status"),
                    confidence        = payload.get("confidence"),
                    arrival_hours     = payload.get("arrival_hours"),
                    arrival_text      = payload.get("arrival_text"),
                    sirini_datetime   = payload.get("sirini_datetime"),
                    created_at        = datetime.utcnow(),
                )
            )
            conn.commit()
            return result.inserted_primary_key[0]

    def get_prediction_history(self, limit: int = 96) -> list[dict]:
        """Ambil N prediksi terbaru, terurut lama→baru."""
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(prediction_logs_table)
                .order_by(desc(prediction_logs_table.c.id))
                .limit(limit)
            ).fetchall()
        result = [dict(r._mapping) for r in rows]
        result.reverse()
        return result

    def get_latest_prediction(self) -> Optional[dict]:
        """Ambil prediksi paling terbaru."""
        history = self.get_prediction_history(limit=1)
        return history[0] if history else None

    def get_prediction_stats(self) -> dict:
        """Statistik agregat dari semua prediksi."""
        with self.engine.connect() as conn:
            row = conn.execute(text("""
                SELECT
                    COUNT(*)                                    AS total,
                    AVG(tma_jasinga)                            AS avg_tma_jas,
                    MAX(tma_jasinga)                            AS max_tma_jas,
                    AVG(tma_prediksi)                           AS avg_tma_pred,
                    MAX(tma_prediksi)                           AS max_tma_pred,
                    SUM(status = 'NORMAL')                      AS n_normal,
                    SUM(status IN ('SIAGA','SIAGA_1','SIAGA_2')) AS n_siaga,
                    SUM(status = 'WASPADA')                     AS n_waspada,
                    SUM(status = 'AWAS')                        AS n_awas
                FROM sideba_prediction_logs
            """)).fetchone()
        return dict(row._mapping) if row else {}

    # ── BMKG Logs ─────────────────────────────────────────────────────────────

    def save_bmkg(self, adm4: str, location_name: str, data: dict) -> None:
        with self.engine.connect() as conn:
            conn.execute(insert(bmkg_logs_table).values(
                adm4          = adm4,
                location_name = location_name,
                temperature   = data.get("temperature"),
                humidity      = data.get("humidity"),
                rainfall_mm   = data.get("rainfall", 0.0),
                wind_speed    = data.get("wind_speed"),
                weather_desc  = data.get("weather_desc"),
                weather_en    = data.get("weather_en"),
                icon          = data.get("icon"),
                local_time    = data.get("local_time"),
                created_at    = datetime.utcnow(),
            ))
            conn.commit()

    # ── Retrain Logs ──────────────────────────────────────────────────────────

    def save_retrain_log(self, payload: dict) -> None:
        with self.engine.connect() as conn:
            conn.execute(insert(retrain_logs_table).values(
                rows_used  = payload.get("rows_used"),
                r2_score   = payload.get("r2_score"),
                mae        = payload.get("mae"),
                accuracy   = payload.get("accuracy"),
                f1_score   = payload.get("f1_score"),
                status     = payload.get("status", "success"),
                notes      = payload.get("notes"),
                created_at = datetime.utcnow(),
            ))
            conn.commit()

    def get_last_retrain(self) -> Optional[dict]:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(retrain_logs_table)
                .order_by(desc(retrain_logs_table.c.id))
                .limit(1)
            ).fetchone()
        return dict(row._mapping) if row else None

    # ── Export untuk Retraining ────────────────────────────────────────────────

    def export_for_training(self, limit: int = 10000) -> list[dict]:
        """
        Join AWLR Jasinga+Cikande berdasarkan sirini_datetime yang sama.
        Output: list of dict siap dijadikan DataFrame untuk retraining.
        """
        with self.engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT
                    j.sirini_datetime AS datetime,
                    j.tma             AS tma_jas,
                    j.debit           AS debit_jas,
                    c.tma             AS tma_cik,
                    c.debit           AS debit_cik
                FROM sideba_awlr_logs j
                JOIN sideba_awlr_logs c
                    ON  j.sirini_datetime = c.sirini_datetime
                    AND c.station_id      = 30
                WHERE j.station_id = 31
                  AND j.tma IS NOT NULL
                  AND c.tma IS NOT NULL
                ORDER BY j.sirini_datetime DESC
                LIMIT :lim
            """), {"lim": limit}).fetchall()
        result = [dict(r._mapping) for r in rows]
        result.reverse()
        return result
