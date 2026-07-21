"""
SIDEBA — src/scheduler/cronjob.py
APScheduler jobs:
  - Setiap 15 menit : pipeline (fetch → predict → simpan ke DB)
  - Setiap  5 menit : cek perubahan status → kirim notifikasi Telegram jika naik
  - Setiap 1 bulan  : retrain model dari data MySQL terbaru (tgl 1 jam 02:00)
"""

import os
import logging
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("sideba.scheduler")

FETCH_INTERVAL_MIN   = int(os.getenv("FETCH_INTERVAL_MINUTES",  15))
NOTIFY_CHECK_MIN     = int(os.getenv("NOTIFY_CHECK_MINUTES",     5))
RETRAIN_INTERVAL_HR  = int(os.getenv("RETRAIN_INTERVAL_HOURS",  24))
RETRAIN_MIN_ROWS     = int(os.getenv("RETRAIN_MIN_ROWS",        100))

_scheduler: BackgroundScheduler = None


# ── Job 1: Pipeline Prediksi (15 menit) ──────────────────────────────────────
def _job_pipeline():
    try:
        from src.scheduler.orchestrator import run_pipeline
        result = run_pipeline(silent=False)
        if not result.get("success"):
            logger.error(f"[CRON] Pipeline gagal: {result.get('error')}")
    except Exception:
        logger.exception("[CRON] Exception di job_pipeline")


# ── Job 2: Cek Status & Notifikasi Telegram (5 menit) ────────────────────────
# State tracker: simpan status terakhir yang berhasil dikirim notifikasinya
_notify_state = {
    "last_status":         None,   # status terakhir yang sudah diproses
    "last_notified_status": None,  # status terakhir yang berhasil dikirim
    "last_notified_time":  None,   # waktu notifikasi terakhir dikirim
}


def _job_notify():
    """
    Cek prediksi terbaru di DB setiap NOTIFY_CHECK_MIN menit.
    Kirim notifikasi Telegram jika:
      (A) Status NAIK   — selalu kirim tanpa cooldown
      (B) Status TURUN  — kirim 1x sebagai informasi kondisi membaik
      (C) Status TETAP elevated (≥ SIAGA) & cooldown sudah lewat
    """
    try:
        from src.storage.database import DatabaseService
        from src.engine.hydraulics import STATUS_PRIORITY, is_status_elevated
        from src.bot.notifier import get_notifier
        import asyncio

        db     = DatabaseService.get()
        latest = db.get_latest_prediction()
        if not latest:
            logger.debug("[NOTIFY] Belum ada data prediksi di DB")
            return

        new_status = latest.get("status", "NORMAL")
        old_status = _notify_state["last_status"]

        # Update last known status (selalu update meski tidak notif)
        _notify_state["last_status"] = new_status

        new_idx = STATUS_PRIORITY.index(new_status) if new_status in STATUS_PRIORITY else 0
        old_idx = STATUS_PRIORITY.index(old_status) if old_status  in STATUS_PRIORITY else 0
        last_notif_status = _notify_state["last_notified_status"]
        last_notif_time   = _notify_state["last_notified_time"]

        cooldown_sec = int(os.getenv("TELEGRAM_COOLDOWN_MINUTES", 30)) * 60
        now          = datetime.now()

        # ── Tentukan apakah perlu kirim ────────────────────────────────────────
        should_send = False
        reason      = ""

        if old_status is None:
            # Pertama kali sistem jalan
            if new_idx > 0:
                should_send = True
                reason = "startup — status elevated"
        elif new_idx > old_idx:
            # (A) Status NAIK — selalu kirim
            should_send = True
            reason = f"status NAIK: {old_status} → {new_status}"
        elif new_idx < old_idx:
            # (B) Status TURUN — kirim sekali sebagai info kondisi membaik
            already_notif_down = (last_notif_status == new_status)
            if not already_notif_down:
                should_send = True
                reason = f"status TURUN: {old_status} → {new_status} (kondisi membaik)"
        elif new_idx > 0:
            # (C) Status sama tapi elevated — cek cooldown
            if last_notif_time is None:
                should_send = True
                reason = "pertama kali elevated"
            elif (now - last_notif_time).total_seconds() >= cooldown_sec:
                should_send = True
                reason = f"cooldown {cooldown_sec//60} menit lewat (status masih {new_status})"

        if not should_send:
            logger.debug(f"[NOTIFY] Skip — status={new_status}, tidak ada trigger")
            return

        logger.info(f"[NOTIFY] Kirim notifikasi: {reason}")

        # ── Susun data untuk notifikasi ─────────────────────────────────────────
        from src.engine.hydraulics import calculate_arrival, get_status_info
        from src.fetcher.bmkg_fetcher import BmkgFetcher

        arrival = calculate_arrival(
            status  = new_status,
            tma_jas = float(latest.get("tma_jasinga", 0) or 0),
            tma_cik = float(latest.get("tma_cikande", 0) or 0),
            q_jas   = float(latest.get("debit_jasinga", 0) or 0),
            q_cik   = float(latest.get("debit_cikande", 0) or 0),
        )
        try:
            weather = BmkgFetcher().fetch_pasirampo()
        except Exception:
            weather = {}

        prediction = {
            "status":         new_status,
            "tma_prediksi":   latest.get("tma_prediksi", 0),
            "confidence":     latest.get("confidence", 0),
            "reg_model_used": latest.get("reg_model_used", "RF Regressor"),
            "trend_1h":       0.0,
        }

        # ── Kirim notifikasi ──────────────────────────────────────────────────
        from src.bot.notifier import fire_notify
        fire_notify(prediction, arrival, weather)

        # Update state tracker
        _notify_state["last_notified_status"] = new_status
        _notify_state["last_notified_time"]   = now
        logger.info(f"[NOTIFY] Notifikasi dikirim — status={new_status}")

    except Exception:
        logger.exception("[CRON] Exception di _job_notify")


# ── Job 3: Retrain Model (24 jam) ─────────────────────────────────────────────
def _job_retrain():
    try:
        from src.storage.database import DatabaseService
        db = DatabaseService.get()

        last = db.get_last_retrain()
        if last:
            new_rows = db.count_awlr_since(last["created_at"])
            logger.info(f"[CRON] Retrain check: {new_rows} baris baru")
        else:
            new_rows = RETRAIN_MIN_ROWS + 1
            logger.info("[CRON] Retrain pertama kali")

        if new_rows < RETRAIN_MIN_ROWS:
            logger.info(f"[CRON] Skip retrain — {new_rows}/{RETRAIN_MIN_ROWS} baris")
            return

        _do_retrain(db)
    except Exception:
        logger.exception("[CRON] Exception di job_retrain")


def _do_retrain(db):
    """Retrain Regressor (RF) + Classifier (RF) dari data MySQL."""
    import warnings
    import numpy as np
    import pandas as pd
    import pickle
    from sklearn.ensemble import RandomForestRegressor, RandomForestClassifier
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import r2_score, mean_absolute_error, accuracy_score, f1_score
    from src.engine.predictor import build_features, RF_REG_PATH, RF_CLF_PATH
    from src.engine.hydraulics import classify_tma

    if not RF_REG_PATH or not RF_CLF_PATH:
        logger.error("[RETRAIN] Path model tidak terkonfigurasi di .env")
        return

    logger.info("[RETRAIN] Ekspor data dari MySQL...")
    rows = db.export_for_training(limit=20000)
    if len(rows) < RETRAIN_MIN_ROWS:
        logger.warning(f"[RETRAIN] Data tidak cukup: {len(rows)} baris")
        db.save_retrain_log({"rows_used": len(rows), "status": "failed",
                             "notes": f"Data < {RETRAIN_MIN_ROWS}"})
        return

    df = pd.DataFrame(rows)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.sort_values("datetime").reset_index(drop=True)
    for col in ["rain_jasinga_mm", "rain_cikande_mm", "rain_pasirampo_mm"]:
        if col not in df.columns:
            df[col] = 0.0

    records  = df.to_dict("records")
    X_list, y_reg_list, y_clf_list = [], [], []
    window    = 96
    label_map = {"NORMAL": 0, "SIAGA": 1, "WASPADA": 2, "AWAS": 3}

    for i in range(window, len(records)):
        try:
            feat_df = build_features(records[max(0, i - window):i], records[i])
            y_reg   = float(records[i].get("tma_cik", 0.0))
            y_clf   = label_map.get(classify_tma(y_reg), 0)
            X_list.append(feat_df.iloc[[-1]])
            y_reg_list.append(y_reg)
            y_clf_list.append(y_clf)
        except Exception:
            continue

    if len(X_list) < 50:
        logger.warning(f"[RETRAIN] Hanya {len(X_list)} sampel valid")
        return

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        X   = pd.concat(X_list, ignore_index=True).fillna(0)
        y_r = np.array(y_reg_list)
        y_c = np.array(y_clf_list)

    X_tr, X_te, yr_tr, yr_te, yc_tr, yc_te = train_test_split(
        X, y_r, y_c, test_size=0.2, random_state=42
    )
    feature_cols  = list(X.columns)
    status_labels = ["NORMAL", "SIAGA", "WASPADA", "AWAS"]

    # Retrain RF Regressor
    reg = RandomForestRegressor(n_estimators=200, n_jobs=-1, random_state=42)
    reg.fit(X_tr, yr_tr)
    r2  = round(r2_score(yr_te, reg.predict(X_te)), 4)
    mae = round(mean_absolute_error(yr_te, reg.predict(X_te)) * 100, 2)
    logger.info(f"[RETRAIN] RF Reg — R²={r2}  MAE={mae}cm")
    with open(RF_REG_PATH, "wb") as f:
        pickle.dump({"model": reg, "feature_cols": feature_cols}, f)

    # Retrain RF Classifier
    clf = RandomForestClassifier(
        n_estimators=200, class_weight="balanced", n_jobs=-1, random_state=42
    )
    clf.fit(X_tr, yc_tr)
    acc = round(accuracy_score(yc_te, clf.predict(X_te)), 4)
    f1  = round(f1_score(yc_te, clf.predict(X_te), average="weighted", zero_division=0), 4)
    logger.info(f"[RETRAIN] RF Clf — Acc={acc:.1%}  F1={f1:.4f}")
    with open(RF_CLF_PATH, "wb") as f:
        pickle.dump({"model": clf, "feature_cols": feature_cols,
                     "status_labels": status_labels}, f)

    # Hot-reload model di predictor
    from src.engine.predictor import _store
    _store._ready = False
    _store.load()

    db.save_retrain_log({
        "rows_used": len(X_list), "r2_score": r2,
        "mae": mae / 100, "accuracy": acc, "f1_score": f1,
        "status": "success",
        "notes": f"Auto-retrain {datetime.now().strftime('%Y-%m-%d %H:%M')}",
    })
    logger.info("[RETRAIN] Selesai ✓")


# ── Scheduler Control ─────────────────────────────────────────────────────────
def start_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        return

    _scheduler = BackgroundScheduler(
        timezone="Asia/Jakarta",
        job_defaults={"misfire_grace_time": 60, "coalesce": True},
    )

    # Job 1: Pipeline prediksi
    _scheduler.add_job(
        _job_pipeline,
        IntervalTrigger(minutes=FETCH_INTERVAL_MIN),
        id="pipeline", name="Flood Prediction Pipeline",
        replace_existing=True,
    )

    # Job 2: Cek status & notifikasi Telegram
    _scheduler.add_job(
        _job_notify,
        IntervalTrigger(minutes=NOTIFY_CHECK_MIN),
        id="notify", name="Telegram Status Notifier",
        replace_existing=True,
    )

    # Job 3: Retrain model (Sebulan sekali: Tanggal 1 jam 02:00)
    _scheduler.add_job(
        _job_retrain,
        CronTrigger(day=1, hour=2, minute=0),
        id="retrain", name="Auto Model Retrain",
        replace_existing=True,
    )

    _scheduler.start()
    logger.info(
        f"[SCHEDULER] Started — "
        f"Pipeline: {FETCH_INTERVAL_MIN}m | "
        f"Notify: {NOTIFY_CHECK_MIN}m | "
        f"Retrain: Bulanan (Tgl 1, 02:00)"
    )

    # Jalankan pipeline + cek notifikasi segera saat startup
    _job_pipeline()
    _job_notify()


def stop_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("[SCHEDULER] Stopped")
