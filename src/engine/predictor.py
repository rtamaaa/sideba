"""
SIDEBA — src/engine/predictor.py

ML Inference Engine:
  ▸ RF REGRESSOR   → Prediksi TMA numerik (meter)
  ▸ RF CLASSIFIER  → Klasifikasi status bahaya
  ▸ THRESHOLD BBWS → Last-resort jika model gagal load

Konfigurasi via .env:
  REGRESSOR   = rf_regressor.pkl
  CLASSIFIER  = rf_classifier.pkl
"""

import os
import pickle
import logging
import warnings
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Tuple
from pathlib import Path
from dotenv import load_dotenv

warnings.filterwarnings("ignore")
load_dotenv()

logger = logging.getLogger("sideba.predictor")

# ── Root project directory (sideba/) ───────────────────────────────────────────
ROOT_DIR = Path(__file__).parent.parent.parent


def _model_path(env_key: str) -> str:
    """
    Resolve path model dari .env.
    - Jika nilai .env adalah path absolut → pakai langsung
    - Jika nilai .env adalah nama file saja → cari di ROOT_DIR
    - Jika env_key tidak diset → return string kosong
    """
    val = os.getenv(env_key, "").strip()
    if not val:
        return ""
    p = Path(val)
    if p.is_absolute():
        return str(p)
    return str(ROOT_DIR / p)


# ── Path model — dikonfigurasi via .env ────────────────────────────────────────
RF_REG_PATH = _model_path("REGRESSOR")    # rf_regressor.pkl
RF_CLF_PATH = _model_path("CLASSIFIER")  # rf_classifier.pkl


# ── Status labels ───────────────────────────────────────────────────────────────
DEFAULT_STATUS_LABELS = ["NORMAL", "SIAGA", "WASPADA", "AWAS"]

# ── Threshold Dinamis Pasirampo (dari /config) ──────────────────────────────────
PAS_NORMAL_MAX  = float(os.getenv("THRESHOLD_PASIRAMPO_NORMAL_MAX",  4.99))
PAS_SIAGA_MAX   = float(os.getenv("THRESHOLD_PASIRAMPO_SIAGA_MAX",   5.99))
PAS_WASPADA_MAX = float(os.getenv("THRESHOLD_PASIRAMPO_WASPADA_MAX", 6.95))

THRESHOLDS_PASIRAMPO = {
    "NORMAL":  (0.0,                          PAS_NORMAL_MAX),
    "SIAGA":   (round(PAS_NORMAL_MAX + 0.01, 2),  PAS_SIAGA_MAX),
    "WASPADA": (round(PAS_SIAGA_MAX  + 0.01, 2),  PAS_WASPADA_MAX),
    "AWAS":    (round(PAS_WASPADA_MAX + 0.01, 2), 9999.),
}

# ── Threshold Statis (untuk backward compat dengan hydraulics.py) ───────────────
THRESHOLDS = {
    "NORMAL":  (0.0,  4.99),
    "SIAGA":   (5.0,  5.99),
    "WASPADA": (6.0,  6.95),
    "AWAS":    (7.0,  9999.),
}


# ── Model Store ─────────────────────────────────────────────────────────────────
class _ModelStore:
    """Menyimpan RF Regressor + RF Classifier dalam memori."""

    def __init__(self):
        self.rf_reg:        object = None
        self.rf_clf:        object = None
        self.rf_reg_feats:  list   = []
        self.rf_clf_feats:  list   = []
        self.rf_clf_labels: list   = DEFAULT_STATUS_LABELS
        self._ready = False

    def load(self) -> None:
        ok_reg = ok_clf = False

        # ── RF Regressor ──────────────────────────────────────────────────────
        try:
            m, f, _ = self._open_pkl(RF_REG_PATH)
            self.rf_reg       = m
            self.rf_reg_feats = f
            ok_reg = True
            logger.info(f"[MODEL] ✓ RF Regressor: {RF_REG_PATH}")
        except Exception as e:
            logger.error(f"[MODEL] ✗ RF Regressor gagal load: {e}")

        # ── RF Classifier ─────────────────────────────────────────────────────
        try:
            m, f, lbl = self._open_pkl(RF_CLF_PATH)
            self.rf_clf        = m
            self.rf_clf_feats  = f
            self.rf_clf_labels = lbl
            ok_clf = True
            logger.info(f"[MODEL] ✓ RF Classifier: {RF_CLF_PATH}")
        except Exception as e:
            logger.error(f"[MODEL] ✗ RF Classifier gagal load: {e}")

        self._ready = ok_reg and ok_clf
        if not self._ready:
            logger.warning("[MODEL] Salah satu model gagal load — akan pakai Threshold BBWS.")

    def _open_pkl(self, path: str) -> Tuple[object, list, list]:
        """Buka .pkl, mendukung format dict maupun model mentah."""
        with open(path, "rb") as f:
            data = pickle.load(f)
        if isinstance(data, dict):
            model  = data.get("model", data)
            feats  = data.get("feature_cols", [])
            labels = data.get("status_labels", DEFAULT_STATUS_LABELS)
        else:
            model, feats, labels = data, [], DEFAULT_STATUS_LABELS
        return model, feats, labels

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def any_ready(self) -> bool:
        return self.rf_reg is not None or self.rf_clf is not None


_store = _ModelStore()

# ── Feature Engineering ─────────────────────────────────────────────────────────
S = 4  # 4 step × 15 menit = 1 jam


def build_features(history: list[dict], current: dict) -> pd.DataFrame:
    """
    Membangun feature matrix yang identik dengan saat training.
    80 fitur sesuai training_summary_multistation.json.

    Args:
        history: list of dict lama→baru, min 48 baris (12 jam @ 15 menit)
        current: dict data terkini

    Returns:
        DataFrame berisi semua 80 fitur
    """
    if history:
        df = pd.DataFrame(history)
        df["datetime"] = pd.to_datetime(df["datetime"])
        df = df.sort_values("datetime").reset_index(drop=True)
    else:
        now  = datetime.now()
        rows = []
        for i in range(48, 0, -1):
            r = current.copy()
            r["datetime"] = now - pd.Timedelta(minutes=15 * i)
            rows.append(r)
        df = pd.DataFrame(rows)

    curr_row = current.copy()
    curr_row["datetime"] = pd.Timestamp(datetime.now())
    df = pd.concat([df, pd.DataFrame([curr_row])], ignore_index=True)

    # Pastikan semua kolom numerik tersedia
    base_cols = [
        "tma_jas", "debit_jas", "tma_cik", "debit_cik",
        "rain_jasinga_mm", "rain_cikande_mm", "rain_pasirampo_mm",
    ]
    for col in base_cols:
        if col not in df.columns:
            df[col] = 0.0
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    # Auto-correct unit: > 15 diasumsikan cm
    df["tma_jas"] = df["tma_jas"].apply(lambda x: x / 100.0 if x > 15 else x)
    df["tma_cik"] = df["tma_cik"].apply(lambda x: x / 100.0 if x > 15 else x)

    # Resample reguler 15 menit
    df = df.set_index("datetime")
    df = df.resample("15min").mean(numeric_only=True).ffill().bfill()

    # ── Lag Jasinga ───────────────────────────────────────────────────────────
    for h in [1, 2, 3, 4, 6, 8, 10, 12]:
        df[f"tma_jas_lag_{h}h"]   = df["tma_jas"].shift(h * S).bfill()
        df[f"debit_jas_lag_{h}h"] = df["debit_jas"].shift(h * S).bfill()

    # ── Lag Cikande ───────────────────────────────────────────────────────────
    for step_n, label in [(1, "15m"), (2, "30m"), (4, "1h"), (8, "2h"), (12, "3h")]:
        df[f"tma_cik_lag_{label}"]   = df["tma_cik"].shift(step_n).bfill()
        df[f"debit_cik_lag_{label}"] = df["debit_cik"].shift(step_n).bfill()

    # ── Rolling Stats Jasinga ─────────────────────────────────────────────────
    for wh, lbl in [(3, "3h"), (6, "6h"), (12, "12h")]:
        w = wh * S
        df[f"tma_jas_mean_{lbl}"] = df["tma_jas"].shift(1).rolling(w, min_periods=1).mean().bfill()
        df[f"tma_jas_max_{lbl}"]  = df["tma_jas"].shift(1).rolling(w, min_periods=1).max().bfill()
        df[f"tma_jas_std_{lbl}"]  = df["tma_jas"].shift(1).rolling(w, min_periods=1).std().fillna(0)

    # ── Rolling Stats Cikande ─────────────────────────────────────────────────
    for wh, lbl in [(1, "1h"), (3, "3h"), (6, "6h")]:
        w = wh * S
        df[f"tma_cik_mean_{lbl}"] = df["tma_cik"].shift(1).rolling(w, min_periods=1).mean().bfill()
        df[f"tma_cik_max_{lbl}"]  = df["tma_cik"].shift(1).rolling(w, min_periods=1).max().bfill()
        df[f"tma_cik_std_{lbl}"]  = df["tma_cik"].shift(1).rolling(w, min_periods=1).std().fillna(0)

    # ── Rainfall Lag & Sum ────────────────────────────────────────────────────
    for loc in ["jasinga", "cikande", "pasirampo"]:
        col = f"rain_{loc}_mm"
        if col not in df.columns:
            df[col] = 0.0
        for h in [1, 2, 3, 6]:
            df[f"rain_{loc}_lag_{h}h"] = df[col].shift(h * S).bfill()
        for wh, lbl in [(3, "3h"), (6, "6h"), (12, "12h")]:
            df[f"rain_{loc}_sum_{lbl}"] = df[col].shift(1).rolling(wh * S, min_periods=1).sum().bfill()

    # ── Trend & Spasial ───────────────────────────────────────────────────────
    df["tma_jas_trend_1h"]  = (df["tma_jas"] - df["tma_jas"].shift(S).bfill())
    df["tma_cik_trend_15m"] = df["tma_cik"].diff().fillna(0)
    df["tma_cik_trend_1h"]  = (df["tma_cik"] - df["tma_cik"].shift(S).bfill())
    df["tma_jas_cik_ratio"] = df["tma_jas"] / (df["tma_cik"] + 0.01)
    df["tma_jas_cik_diff"]  = df["tma_jas"] - df["tma_cik"]
    df["rain_total_das"]        = df["rain_jasinga_mm"] + df["rain_cikande_mm"] + df["rain_pasirampo_mm"]
    df["rain_total_das_sum_6h"] = df["rain_total_das"].shift(1).rolling(6 * S, min_periods=1).sum().bfill()

    # ── Temporal ──────────────────────────────────────────────────────────────
    df["hour"]            = df.index.hour
    df["month"]           = df.index.month
    df["day_of_week"]     = df.index.dayofweek
    df["is_rainy_season"] = df["month"].apply(lambda m: 1 if m in [11, 12, 1, 2, 3] else 0)
    df["hour_sin"]        = np.sin(2 * np.pi * df["hour"] / 24)
    df["hour_cos"]        = np.cos(2 * np.pi * df["hour"] / 24)
    df["month_sin"]       = np.sin(2 * np.pi * df["month"] / 12)
    df["month_cos"]       = np.cos(2 * np.pi * df["month"] / 12)

    return df


def _prepare_X(df: pd.DataFrame, feature_cols: list) -> pd.DataFrame:
    """Siapkan 1 baris fitur, pastikan semua kolom ada (isi 0 jika tidak)."""
    row = df.iloc[[-1]].copy()
    if feature_cols:
        for col in feature_cols:
            if col not in row.columns:
                row[col] = 0.0
        return row[feature_cols].fillna(0)
    return row.select_dtypes(include=[np.number]).fillna(0)


def _threshold_status(tma: float) -> str:
    """Klasifikasi berdasarkan threshold dinamis Pasirampo — last-resort."""
    for status, (lo, hi) in THRESHOLDS_PASIRAMPO.items():
        if lo <= tma <= hi:
            return status
    return "AWAS" if tma >= THRESHOLDS_PASIRAMPO["AWAS"][0] else "NORMAL"


def classify_manual_status(current: dict) -> str:
    """Klasifikasi status simulasi dari input manual preset (Jasinga/Cikande)."""
    tma_jas = float(current.get("tma_jas", current.get("tma_jasinga", 0)) or 0.0)
    tma_cik = float(current.get("tma_cik", current.get("tma_cikande", 0)) or 0.0)
    tma_ref = max(tma_jas, tma_cik)
    return _threshold_status(tma_ref)


# ── Predictor ───────────────────────────────────────────────────────────────────
class Predictor:
    """
    ML Predictor menggunakan Random Forest:
      TMA (numerik) : RF Regressor
      Status        : RF Classifier → Threshold BBWS (last resort)

    Usage:
        pred   = Predictor()
        result = pred.predict(current_dict, history_list)
    """

    def __init__(self):
        if not _store.any_ready:
            _store.load()

    # ── Regressor: TMA numerik ─────────────────────────────────────────────────
    def _predict_tma(self, X: pd.DataFrame) -> Tuple[float, str]:
        """Return: (tma_meter, model_name_used)"""
        if _store.rf_reg is not None:
            try:
                X_rf = _prepare_X(X.copy(), _store.rf_reg_feats)
                val  = float(_store.rf_reg.predict(X_rf)[0])
                return round(val, 4), "RF Regressor"
            except Exception as e:
                logger.error(f"[PREDICTOR] RF Regressor gagal: {e}")
        return 0.0, "No Regressor"

    def _calibrate_confidence(self, conf: float) -> float:
        """
        Kalibrasi kepercayaan model — tidak pernah tepat 100%.
        Formula: conf - 0.015 * conf² → maks 98.5%.
        """
        if conf <= 0.0:
            return 0.0
        calibrated = conf - 0.015 * (conf ** 2)
        return round(max(0.0, min(calibrated, 0.985)), 4)

    # ── Classifier: Status ─────────────────────────────────────────────────────
    def _predict_status(self, X: pd.DataFrame, tma_pred: float) -> Tuple[str, float, dict, str]:
        """Return: (status, confidence, probabilities_dict, model_name_used)"""
        if _store.rf_clf is not None:
            try:
                X_rf   = _prepare_X(X.copy(), _store.rf_clf_feats)
                idx    = int(_store.rf_clf.predict(X_rf)[0])
                labels = _store.rf_clf_labels
                status = labels[idx] if idx < len(labels) else "NORMAL"
                probs  = _store.rf_clf.predict_proba(X_rf)[0]
                conf   = self._calibrate_confidence(float(probs[idx]))
                prob_d = {labels[i]: round(float(p), 4) for i, p in enumerate(probs)}
                return status, conf, prob_d, "RF Classifier"
            except Exception as e:
                logger.warning(f"[PREDICTOR] RF Classifier gagal: {e}")

        # Last resort: Threshold BBWS
        status = _threshold_status(tma_pred)
        logger.warning("[PREDICTOR] Menggunakan Threshold BBWS sebagai last resort")
        return status, 0.0, {s: 0.0 for s in DEFAULT_STATUS_LABELS}, "Threshold BBWS"

    # ── Predict (public) ──────────────────────────────────────────────────────
    def predict(self, current: dict, history: list[dict]) -> dict:
        """
        Jalankan prediksi:
          1. Build feature matrix (80 fitur)
          2. RF Regressor → TMA numerik
          3. RF Classifier → Status bahaya
          4. Override AWAS jika TMA ≥ threshold AWAS
          5. Return dict lengkap

        Args:
            current : dict fitur terkini (tma_jas, tma_cik, rain_*, debit_*)
            history : list of dict lama→baru (min 48 baris dianjurkan)

        Returns:
            dict: {tma_prediksi, status, confidence, probabilities,
                   reg_model_used, clf_model_used, trend_1h, error}
        """
        if not _store.any_ready:
            _store.load()

        try:
            # 1. Feature engineering
            feat_df = build_features(history, current)

            # 2. Prediksi TMA
            tma_pred, reg_model = self._predict_tma(feat_df)
            tma_pred = max(0.0, round(tma_pred, 3))

            # 3. Prediksi Status
            status, conf, probs, clf_model = self._predict_status(feat_df, tma_pred)

            # 4. Override AWAS jika TMA melampaui threshold
            if tma_pred >= THRESHOLDS_PASIRAMPO["AWAS"][0] and status != "AWAS":
                logger.warning(
                    f"[PREDICTOR] Override AWAS: TMA={tma_pred:.3f}m "
                    f"≥ {THRESHOLDS_PASIRAMPO['AWAS'][0]}m (classifier: {status})"
                )
                status = "AWAS"

            # 5. Trend TMA Jasinga (untuk arrival time)
            trend = float(feat_df.iloc[-1].get("tma_jas_trend_1h", 0.0))

            return {
                "tma_prediksi":   tma_pred,
                "status":         status,
                "confidence":     conf,
                "probabilities":  probs,
                "reg_model_used": reg_model,
                "clf_model_used": clf_model,
                "model_used":     f"{reg_model} + {clf_model}",
                "trend_1h":       round(trend, 4),
                "error":          None,
            }

        except Exception as exc:
            logger.error(f"[PREDICTOR] Exception: {exc}", exc_info=True)
            tma_fb = float(current.get("tma_cik") or current.get("tma_jas") or 0.0)
            return {
                "tma_prediksi":   round(tma_fb, 3),
                "status":         _threshold_status(tma_fb),
                "confidence":     0.0,
                "probabilities":  {s: 0.0 for s in DEFAULT_STATUS_LABELS},
                "reg_model_used": "Emergency Fallback",
                "clf_model_used": "Threshold BBWS",
                "model_used":     "Emergency Fallback",
                "trend_1h":       0.0,
                "error":          str(exc),
            }

    @staticmethod
    def is_ready() -> bool:
        return _store.any_ready

    @staticmethod
    def model_info() -> dict:
        return {
            "regressor":  {
                "name":     "RF Regressor",
                "path":     RF_REG_PATH,
                "loaded":   _store.rf_reg is not None,
                "features": len(_store.rf_reg_feats),
            },
            "classifier": {
                "name":     "RF Classifier",
                "path":     RF_CLF_PATH,
                "loaded":   _store.rf_clf is not None,
                "features": len(_store.rf_clf_feats),
                "labels":   _store.rf_clf_labels,
            },
            "last_resort":    "Threshold BBWS (always available)",
            "ready":          _store.ready,
            "any_ready":      _store.any_ready,
            "status_labels":  DEFAULT_STATUS_LABELS,
        }


# ── Auto-load saat import ───────────────────────────────────────────────────────
_store.load()
