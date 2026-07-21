"""
SIDEBA — src/scheduler/orchestrator.py
Pipeline prediksi banjir yang dijalankan setiap 15 menit.

Urutan:
  1. Fetch AWLR (Jasinga + Cikande) → simpan MySQL
  2. Fetch BMKG (3 lokasi) → simpan MySQL
  3. Build feature vector dari history + current
  4. Predict TMA (RF Regressor) + Status (RF Classifier)
  5. Hitung arrival time dinamis via Q/A kinematik
  6. Simpan hasil prediksi ke MySQL
  7. Notifikasi Telegram jika status naik
"""

import logging
from datetime import datetime
from typing import Optional

from src.fetcher.awlr_fetcher import fetch_both_stations
from src.fetcher.bmkg_fetcher import BmkgFetcher
from src.storage.database import DatabaseService
from src.engine.predictor import Predictor
from src.engine.hydraulics import calculate_arrival, get_status_info

logger = logging.getLogger("sideba.orchestrator")

_predictor: Optional[Predictor] = None
_bmkg:      Optional[BmkgFetcher]     = None


def _get_predictor() -> Predictor:
    global _predictor
    if _predictor is None:
        _predictor = Predictor()
    return _predictor


def _get_bmkg() -> BmkgFetcher:
    global _bmkg
    if _bmkg is None:
        _bmkg = BmkgFetcher()
    return _bmkg


def run_pipeline(silent: bool = False) -> dict:
    """
    Satu siklus pipeline. silent=True menekan log (untuk HTTP request).
    Returns dict lengkap yang langsung bisa disajikan ke API / WebSocket.
    """
    log = logger.debug if silent else logger.info
    log("=" * 60)
    log(f"[PIPELINE] Start: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    db   = DatabaseService.get()
    result = {
        "success": False, "saved": False, "skipped": False,
        "data_stale": False, "error": None,
    }

    # ── 1. Fetch AWLR ──────────────────────────────────────────────────────────
    log("[PIPELINE] Step 1: Fetch AWLR Sirini...")
    awlr = fetch_both_stations()

    if not awlr["ok"]:
        result["error"] = "Gagal fetch salah satu atau kedua stasiun AWLR"
        logger.error(f"[PIPELINE] {result['error']}")
        # Lanjutkan dengan data terakhir dari DB jika ada
        jas_data = cik_data = None
    else:
        jas_data = awlr["jasinga"]
        cik_data = awlr["cikande"]

        # Simpan ke DB
        saved_jas = db.save_awlr(31, "Jasinga",  jas_data)
        saved_cik = db.save_awlr(30, "Cikande",  cik_data)
        result["saved"]      = saved_jas or saved_cik
        result["data_stale"] = bool(jas_data.get("is_stale") or cik_data.get("is_stale"))

        log(
            f"[PIPELINE] AWLR — "
            f"Jasinga: TMA={jas_data.get('tma')} m | "
            f"Cikande: TMA={cik_data.get('tma')} m | "
            f"saved={result['saved']}"
        )

    # ── 2. Fetch BMKG ──────────────────────────────────────────────────────────
    log("[PIPELINE] Step 2: Fetch BMKG...")
    bmkg = _get_bmkg()
    weather = bmkg.fetch_all()  # {jasinga, cikande, pasirampo}
    try:
        from src.fetcher.bmkg_fetcher import ADM4_JASINGA, ADM4_PASIRAMPO, ADM4_CIKANDE
        db.save_bmkg(ADM4_JASINGA,   "Jasinga",   weather["jasinga"])
        db.save_bmkg(ADM4_PASIRAMPO, "Pasirampo", weather["pasirampo"])
        db.save_bmkg(ADM4_CIKANDE,   "Cikande",   weather["cikande"])
    except Exception as exc:
        logger.warning(f"[PIPELINE] Gagal simpan BMKG ke DB: {exc}")

    rain_jas   = float(weather["jasinga"].get("rainfall")   or 0.0)
    rain_cik   = float(weather["cikande"].get("rainfall")   or 0.0)
    rain_pasir = float(weather["pasirampo"].get("rainfall") or 0.0)
    log(f"[PIPELINE] BMKG rain — Jas:{rain_jas}mm Cik:{rain_cik}mm Pasir:{rain_pasir}mm")

    # ── 3. Susun current data & history ────────────────────────────────────────
    # Fallback ke nilai terakhir di DB jika fetch gagal
    if jas_data is None:
        jas_hist = db.get_awlr_history(31, limit=1)
        jas_data = {"tma": jas_hist[-1]["tma"] if jas_hist else 0.0,
                    "debit": jas_hist[-1]["debit"] if jas_hist else 0.0}
    if cik_data is None:
        cik_hist = db.get_awlr_history(30, limit=1)
        cik_data = {"tma": cik_hist[-1]["tma"] if cik_hist else 0.0,
                    "debit": cik_hist[-1]["debit"] if cik_hist else 0.0}

    current = {
        "tma_jas":          float(jas_data.get("tma")   or 0.0),
        "debit_jas":        float(jas_data.get("debit") or 0.0),
        "tma_cik":          float(cik_data.get("tma")   or 0.0),
        "debit_cik":        float(cik_data.get("debit") or 0.0),
        "rain_jasinga_mm":  rain_jas,
        "rain_cikande_mm":  rain_cik,
        "rain_pasirampo_mm":rain_pasir,
    }

    # Ambil history dari DB (96 baris = 24 jam @ 15 menit)
    jas_hist = db.get_awlr_history(31, limit=96)
    cik_hist = db.get_awlr_history(30, limit=96)

    # Merge history: gunakan timestamp Jasinga sebagai referensi
    history = []
    cik_map = {r["sirini_datetime"]: r for r in cik_hist}
    for j in jas_hist:
        dt  = j.get("sirini_datetime") or j.get("created_at")
        c   = cik_map.get(str(dt)[:16], {})  # match hingga menit
        history.append({
            "datetime":         dt,
            "tma_jas":          j.get("tma", 0.0),
            "debit_jas":        j.get("debit", 0.0),
            "tma_cik":          c.get("tma", current["tma_cik"]),
            "debit_cik":        c.get("debit", current["debit_cik"]),
            "rain_jasinga_mm":  rain_jas,
            "rain_cikande_mm":  rain_cik,
            "rain_pasirampo_mm":rain_pasir,
        })

    # ── 4. Predict ─────────────────────────────────────────────────────────────
    log("[PIPELINE] Step 3: Running ML Prediction...")
    predictor  = _get_predictor()
    prediction = predictor.predict(current, history)
    log(
        f"[PIPELINE] Prediksi — TMA={prediction['tma_prediksi']:.3f}m "
        f"Status={prediction['status']} Confidence={prediction['confidence']:.2%}"
    )

    # ── 5. Hitung Arrival Time (Dinamis Q/A) ──────────────────────────────────
    log("[PIPELINE] Step 4: Hydraulic arrival time (Q/A dinamis)...")
    arrival = calculate_arrival(
        status  = prediction["status"],
        tma_jas = current["tma_jas"],
        tma_cik = current["tma_cik"],
        q_jas   = current["debit_jas"],
        q_cik   = current["debit_cik"],
    )
    log(f"[PIPELINE] Arrival: {arrival['arrival_text']} (metode: {arrival.get('method', 'Q/A')})")

    # ── 6. Simpan Prediksi ke DB ───────────────────────────────────────────────
    sirini_dt = jas_data.get("datetime") or cik_data.get("datetime")
    pred_id = db.save_prediction({
        "tma_jasinga":       current["tma_jas"],
        "debit_jasinga":     current["debit_jas"],
        "tma_cikande":       current["tma_cik"],
        "debit_cikande":     current["debit_cik"],
        "rain_jasinga_mm":   rain_jas,
        "rain_cikande_mm":   rain_cik,
        "rain_pasirampo_mm": rain_pasir,
        "tma_prediksi":      prediction["tma_prediksi"],
        "status":            prediction["status"],
        "confidence":        prediction["confidence"],
        "arrival_hours":     arrival["arrival_hours"],
        "arrival_text":      arrival["arrival_text"],
        "sirini_datetime":   sirini_dt,
    })
    log(f"[PIPELINE] Prediksi disimpan: id={pred_id}")

    # ── 7. Notifikasi ditangani oleh _job_notify (cronjob terpisah) ──────────
    # Pipeline hanya simpan data; job_notify yang memantau perubahan status.

    # ── Return Result ──────────────────────────────────────────────────────────
    result.update({
        "success":           True,
        "prediction":        prediction,
        "arrival":           arrival,
        "weather":           weather,
        "current_data":      current,
        "sirini_datetime":   sirini_dt,
        "tma_jasinga":       current["tma_jas"],
        "tma_cikande":       current["tma_cik"],
        "debit_jasinga":     current["debit_jas"],
        "debit_cikande":     current["debit_cik"],
        "tma_prediksi":      prediction["tma_prediksi"],
        "status":            prediction["status"],
        "status_info":       get_status_info(prediction["status"]),
        "confidence":        prediction["confidence"],
        "arrival_hours":     arrival["arrival_hours"],
        "arrival_text":      arrival["arrival_text"],
        "rain_jasinga_mm":   rain_jas,
        "rain_cikande_mm":   rain_cik,
        "rain_pasirampo_mm": rain_pasir,
        "ran_at":            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })

    log(f"[PIPELINE] Done ✓")
    return result
