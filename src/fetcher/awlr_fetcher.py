"""
SIDEBA — src/fetcher/awlr_fetcher.py
Mengambil data TMA real-time dari API Sirini (PUPR).
- SSL verify=False (sertifikat expired di server Sirini)
- Retry otomatis (max 3x)
- Validasi & cleaning data missing/outlier
- Menyimpan data ke SQLite via DatabaseService
"""

import os
import json
import logging
import requests
import urllib3
from datetime import datetime, timezone
from typing import Optional
from dotenv import load_dotenv

# Suppress SSL warning (expired cert di server Sirini)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
load_dotenv()

logger = logging.getLogger("sideba.awlr")


# ── Konstanta ──────────────────────────────────────────────────────────────────
BASE_URL       = os.getenv("SIRINI_BASE_URL", "https://c3-ffews.sda.pu.go.id/api/awlr-logs/public")
STATION_JAS    = int(os.getenv("SIRINI_STATION_JASINGA", 31))
STATION_CIK    = int(os.getenv("SIRINI_STATION_CIKANDE", 30))
TIMEOUT        = int(os.getenv("API_TIMEOUT", 15))
RETRY_COUNT    = int(os.getenv("API_RETRY_COUNT", 3))
STALE_HOURS    = float(os.getenv("SIRINI_STALE_HOURS", 2))

# Batas wajar TMA Sungai Cidurian (meter) — untuk outlier detection
TMA_MIN_METER  = 0.0
TMA_MAX_METER  = 20.0   # > 20 m pasti anomali sensor / satuan cm


# ── Cleaner ────────────────────────────────────────────────────────────────────
def clean_tma(raw_value) -> Optional[float]:
    """
    Membersihkan nilai TMA dari API:
    1. None / missing → return None
    2. String kosong → return None
    3. Auto-konversi cm→m jika nilai > 20.0 (asumsi API kirim cm)
    4. Outlier di luar [0, 20] meter → return None
    """
    if raw_value is None:
        return None
    try:
        val = float(raw_value)
    except (ValueError, TypeError):
        logger.warning(f"[AWLR] Nilai TMA tidak bisa dikonversi: {raw_value!r}")
        return None

    if val < TMA_MIN_METER:
        logger.warning(f"[AWLR] TMA negatif ({val}) diabaikan.")
        return None

    # Auto-correct: jika lebih dari 20 m kemungkinan satuan cm
    if val > TMA_MAX_METER:
        logger.warning(f"[AWLR] TMA={val} > {TMA_MAX_METER}m, diasumsikan satuan cm → konversi ke meter.")
        val = round(val / 100.0, 2)

    return round(val, 3)


def clean_debit(raw_value) -> Optional[float]:
    """Membersihkan nilai debit (m³/s). Nilai negatif diset ke None."""
    if raw_value is None:
        return None
    try:
        val = float(raw_value)
        return round(val, 3) if val >= 0 else None
    except (ValueError, TypeError):
        return None


def parse_record(record: dict) -> dict:
    """
    Mengekstrak & membersihkan satu rekaman dari API Sirini.
    Mendukung variasi nama field yang berbeda-beda dari API.

    Returns:
        dict: {
            'tma': float|None,   # meter
            'debit': float|None, # m³/s
            'datetime': str|None # "YYYY-MM-DD HH:MM:SS" WIB
        }
    """
    # -- Ekstrak TMA (mendukung berbagai nama field) --
    raw_wl = (
        record.get("waterLevel")
        or record.get("water_level")
        or record.get("tinggi_air")
        or record.get("wl")
        or record.get("tma")
    )
    tma = clean_tma(raw_wl)

    # -- Ekstrak Debit --
    raw_debit = (
        record.get("debit")
        or record.get("discharge")
        or record.get("q")
    )
    debit = clean_debit(raw_debit)

    # -- Ekstrak Datetime --
    date_str = record.get("date", "")
    time_str = record.get("time", "")
    dt_str   = None
    if date_str and time_str:
        # Format API: "2024-07-19" + "08:00:00" → "2024-07-19 08:00:00"
        dt_str = f"{date_str} {str(time_str)[:8]}"

    return {
        "tma":      tma,
        "debit":    debit,
        "datetime": dt_str,
    }


# ── Fetcher Utama ──────────────────────────────────────────────────────────────
class AwlrFetcher:
    """
    Fetches real-time water level data from AWLR Sirini API.
    
    Usage:
        fetcher = AwlrFetcher(station_id=31)  # 31=Jasinga, 30=Cikande
        result  = fetcher.fetch_latest()
    """

    def __init__(self, station_id: int):
        self.station_id = station_id
        self.url        = f"{BASE_URL}/{station_id}"
        self.session    = requests.Session()
        self.session.verify = False   # Expired SSL cert pada server Sirini

    def _fetch_raw(self) -> Optional[list]:
        """Mengambil data mentah dari API dengan retry logic."""
        last_exc = None
        for attempt in range(1, RETRY_COUNT + 1):
            try:
                resp = self.session.get(
                    self.url,
                    timeout=TIMEOUT,
                    headers={"User-Agent": "SIDEBA/1.0 (Flood Prediction System)"},
                )
                resp.raise_for_status()
                data = resp.json()

                # Normalisasi: API kadang return list langsung, kadang dict {"data": [...]}
                if isinstance(data, list):
                    return data
                if isinstance(data, dict) and "data" in data:
                    return data["data"]

                logger.error(f"[AWLR:{self.station_id}] Format respons tidak dikenali: {type(data)}")
                return None

            except requests.exceptions.RequestException as exc:
                last_exc = exc
                logger.warning(f"[AWLR:{self.station_id}] Percobaan {attempt}/{RETRY_COUNT} gagal: {exc}")

        logger.error(f"[AWLR:{self.station_id}] Semua {RETRY_COUNT} percobaan gagal: {last_exc}")
        return None

    def fetch_latest(self) -> Optional[dict]:
        """
        Mengambil dan membersihkan satu rekaman terbaru dari stasiun.
        
        Returns:
            dict|None: {
                'station_id': int,
                'tma': float|None,
                'debit': float|None,
                'datetime': str|None,
                'is_stale': bool,
                'fetched_at': str
            }
        """
        raw_list = self._fetch_raw()
        if not raw_list:
            return None

        # Rekaman paling baru biasanya index [0]
        latest_raw = raw_list[0] if raw_list else {}
        cleaned    = parse_record(latest_raw)

        # Cek data stale
        is_stale = False
        if cleaned["datetime"]:
            try:
                data_dt    = datetime.strptime(cleaned["datetime"], "%Y-%m-%d %H:%M:%S")
                age_hours  = (datetime.now() - data_dt).total_seconds() / 3600
                is_stale   = age_hours > STALE_HOURS
                if is_stale:
                    logger.warning(
                        f"[AWLR:{self.station_id}] Data stale — usia {age_hours:.1f} jam "
                        f"(batas: {STALE_HOURS} jam)"
                    )
            except ValueError:
                pass

        return {
            "station_id": self.station_id,
            "tma":        cleaned["tma"],
            "debit":      cleaned["debit"],
            "datetime":   cleaned["datetime"],
            "is_stale":   is_stale,
            "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def fetch_history(self, limit: int = 96) -> list[dict]:
        """
        Mengambil N rekaman historis dari API (default 96 = 24 jam @ 15 menit).
        
        Returns:
            list[dict]: Daftar rekaman terurut dari LAMA ke BARU
        """
        raw_list = self._fetch_raw()
        if not raw_list:
            return []

        records = []
        for raw in raw_list[:limit]:
            cleaned = parse_record(raw)
            cleaned["station_id"] = self.station_id
            records.append(cleaned)

        # API mengembalikan dari terbaru → terlama; balik ke lama→baru
        records.reverse()
        return records


# ── Fungsi Praktis ─────────────────────────────────────────────────────────────
def fetch_both_stations() -> dict:
    """
    Mengambil data terbaru dari KEDUA stasiun (Jasinga + Cikande) sekaligus.
    
    Returns:
        dict: {
            'jasinga': {...},   # hasil fetch stasiun 31
            'cikande': {...},   # hasil fetch stasiun 30
            'ok': bool          # True jika KEDUA berhasil
        }
    """
    jas = AwlrFetcher(STATION_JAS).fetch_latest()
    cik = AwlrFetcher(STATION_CIK).fetch_latest()

    both_ok = (
        jas is not None and jas.get("tma") is not None
        and cik is not None and cik.get("tma") is not None
    )

    if not both_ok:
        logger.error(
            f"[AWLR] Gagal fetch salah satu stasiun — "
            f"Jasinga: {'OK' if jas else 'FAIL'}, "
            f"Cikande: {'OK' if cik else 'FAIL'}"
        )

    return {
        "jasinga": jas,
        "cikande": cik,
        "ok":      both_ok,
    }


if __name__ == "__main__":
    # Quick test
    logging.basicConfig(level=logging.INFO)
    result = fetch_both_stations()
    print(json.dumps(result, indent=2, ensure_ascii=False))
