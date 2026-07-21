"""
SIDEBA — src/engine/hydraulics.py

Kalkulasi Arrival Time secara DINAMIS berbasis Metode Kontinuitas (V = Q/A).
Setiap siklus 15 menit, sistem menghitung ulang kecepatan rambat banjir
menggunakan data TMA dan Debit RIIL dari sensor AWLR.

═══════════════════════════════════════════════════════════════════
RUMUS (Laporan Verifikasi §5.2):
  A        = lebar_sungai × TMA             (penampang persegi panjang)
  V        = Q / A                           (kecepatan aliran, m/s)
  Celerity = (5/3) × V                      (kecepatan rambat gelombang kinematik)
  t_segmen = jarak_km × 1000 / celerity     (detik) → konversi ke jam

SEGMEN:
  Jasinga → Cikande   : 66.9 km | lebar Jasinga = 12.5 m
  Cikande → Pasirampo : 9.1 km  | lebar Cikande = 18.5 m
  Total               : 76.0 km

VALIDASI (data riil Laporan Verifikasi):
  Normal  → t ≈ 11.0 jam  (Q_jas=5.81, TMA_jas=0.27 | Q_cik=4.08, TMA_cik=0.66)
  Waspada → t ≈ 6.94 jam  (Q_jas=10.59, TMA_jas=0.39 | Q_cik=62.02, TMA_cik=4.00)
═══════════════════════════════════════════════════════════════════
"""
import os
import logging
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("sideba.hydraulics")

# ── Parameter Fisik Terverifikasi ─────────────────────────────────────────────
LEBAR_JASINGA_M   = 12.5    # meter (rata-rata dari 10–15 m, Lap. Verifikasi §5.1)
LEBAR_CIKANDE_M   = 18.5    # meter (rata-rata dari 15–22 m, Lap. Verifikasi §5.1)

DIST_JAS_CIK_M    = 66_900  # meter (66.9 km alur sungai)
DIST_CIK_PASIR_M  = 9_100   # meter (9.1 km alur sungai)
DIST_TOTAL_KM     = 76.0    # km

# Batas kecepatan untuk keamanan numerik (m/s)
V_MIN_MS   = 0.05   # jika debit/TMA sangat kecil → cegah t → ∞
V_MAX_MS   = 8.0    # batas fisik masuk akal untuk sungai ini

# Load dynamic thresholds for predicted TMA Pasirampo from environment variables
PAS_NORMAL_MAX  = float(os.getenv("THRESHOLD_PASIRAMPO_NORMAL_MAX", 4.99))
PAS_SIAGA_MAX   = float(os.getenv("THRESHOLD_PASIRAMPO_SIAGA_MAX", 5.99))
PAS_WASPADA_MAX = float(os.getenv("THRESHOLD_PASIRAMPO_WASPADA_MAX", 6.95))

# Threshold BBWS Cikande — meter (Laporan Verifikasi §3) - STATIS
THRESHOLDS = {
    "NORMAL":  {"min": 0.0,  "max": 4.99,  "color": "#22c55e", "emoji": "🟢"},
    "SIAGA":   {"min": 5.0,  "max": 5.99,  "color": "#facc15", "emoji": "🟡"},
    "WASPADA": {"min": 6.0,  "max": 6.95,  "color": "#ef4444", "emoji": "🔴"},
    "AWAS":    {"min": 7.0,  "max": 9999., "color": "#7c3aed", "emoji": "🚨"},
}

# Threshold Jasinga — meter (Laporan Verifikasi §3) - STATIS
THRESHOLDS_JASINGA = {
    "NORMAL":  {"min": 0.0,  "max": 1.99},
    "SIAGA":   {"min": 2.0,  "max": 3.99},
    "WASPADA": {"min": 4.0,  "max": 5.99},
    "AWAS":    {"min": 6.0,  "max": 9999.},
}

# Threshold Dinamis Pasirampo (Hilir) — meter (diatur dari /config)
THRESHOLDS_PASIRAMPO = {
    "NORMAL":  {"min": 0.0,  "max": PAS_NORMAL_MAX,  "color": "#22c55e", "emoji": "🟢"},
    "SIAGA":   {"min": round(PAS_NORMAL_MAX + 0.01, 2),  "max": PAS_SIAGA_MAX,  "color": "#facc15", "emoji": "🟡"},
    "WASPADA": {"min": round(PAS_SIAGA_MAX + 0.01, 2),  "max": PAS_WASPADA_MAX,  "color": "#ef4444", "emoji": "🔴"},
    "AWAS":    {"min": round(PAS_WASPADA_MAX + 0.01, 2),  "max": 9999., "color": "#7c3aed", "emoji": "🚨"},
}

STATUS_PRIORITY = ["NORMAL", "SIAGA", "WASPADA", "AWAS"]


# ── Core: Kalkulasi Celerity ───────────────────────────────────────────────────
def _celerity(q_m3s: float, tma_m: float, lebar_m: float) -> float:
    """
    Hitung kecepatan rambat gelombang kinematik (m/s).
      A = lebar x TMA
      V = Q / A
      Celerity = (5/3) x V

    Args:
        q_m3s  : Debit (m3/s), harus >= 0
        tma_m  : Tinggi Muka Air (meter), harus > 0
        lebar_m: Lebar sungai (meter)

    Returns:
        float: Celerity dalam m/s, terjamin dalam [V_MIN_MS, V_MAX_MS]
    """
    if tma_m <= 0 or lebar_m <= 0:
        return V_MIN_MS * (5 / 3)

    if q_m3s <= 0:
        return V_MIN_MS * (5 / 3)

    A = lebar_m * tma_m
    V = q_m3s / A
    V = max(V_MIN_MS, min(V, V_MAX_MS))  # clamp ke batas wajar
    return (5 / 3) * V


def _empirical_celerity_jas(tma_m: float, status: str) -> float:
    """
    Celerity Jasinga berdasarkan interpolasi dari data laporan verifikasi.
    Normal (TMA~0.27): cel=2.87 m/s, Waspada (TMA~0.39): cel=3.62 m/s
    Untuk TMA lebih tinggi, skala proporsional terhadap TMA.
    """
    # Referensi dari Laporan Verifikasi §5.2
    # Normal: Q=5.81 m3/s, TMA=0.27m, cel=2.87 m/s
    # Waspada: Q=10.59 m3/s, TMA=0.39m, cel=3.62 m/s
    # Perkiraan: skala linier antara TMA referensi
    if tma_m <= 0:
        return 2.87
    # Rasio kenaikan dari TMA normal ke waspada
    if tma_m <= 0.27:
        return 2.87
    elif tma_m <= 0.39:
        t = (tma_m - 0.27) / (0.39 - 0.27)
        return 2.87 + t * (3.62 - 2.87)
    else:
        # Ekstrapolasi proporsional: semakin tinggi TMA, semakin cepat
        ratio = (tma_m / 0.39) ** 0.5
        return min(3.62 * ratio, V_MAX_MS * (5 / 3))


def _empirical_celerity_cik(tma_m: float, status: str) -> float:
    """
    Celerity Cikande berdasarkan interpolasi dari data laporan verifikasi.
    Normal (TMA~0.66): cel=0.56 m/s, Waspada (TMA~4.0): cel=1.40 m/s
    Untuk TMA lebih tinggi, skala proporsional.
    """
    # Referensi dari Laporan Verifikasi §5.2
    # Normal: Q=4.08 m3/s, TMA=0.66m, cel=0.56 m/s
    # Waspada: Q=62.02 m3/s, TMA=4.0m, cel=1.40 m/s
    if tma_m <= 0:
        return 0.56
    if tma_m <= 0.66:
        return 0.56
    elif tma_m <= 4.0:
        t = (tma_m - 0.66) / (4.0 - 0.66)
        return 0.56 + t * (1.40 - 0.56)
    else:
        # Ekstrapolasi: semakin tinggi TMA, semakin cepat air
        ratio = (tma_m / 4.0) ** 0.5
        return min(1.40 * ratio, V_MAX_MS * (5 / 3))


def _segment_time_hours(dist_m: float, celerity_ms: float) -> float:
    """Waktu tempuh satu segmen dalam jam: t = d / c."""
    if celerity_ms <= 0:
        return 99.0
    return (dist_m / celerity_ms) / 3600


# ── Public: Calculate Arrival ──────────────────────────────────────────────────
def calculate_arrival(
    status:  str,
    tma_jas: float = 0.0,
    tma_cik: float = 0.0,
    q_jas:   float = 0.0,
    q_cik:   float = 0.0,
    trend_1h: float = 0.0,   # reserved (tidak digunakan dalam Q/A)
) -> dict:
    """
    Hitung arrival time secara DINAMIS dari data sensor AWLR.

    Prioritas data:
      - Jika q_jas > 0 dan tma_jas > 0 → gunakan Q/A (Metode Utama)
      - Jika salah satu tidak tersedia → gunakan nilai empiris dari laporan verifikasi

    Args:
        status   : Status prediksi saat ini (untuk fallback lookup)
        tma_jas  : TMA Jasinga meter (dari sensor)
        tma_cik  : TMA Cikande meter (dari sensor)
        q_jas    : Debit Jasinga m³/s (dari sensor)
        q_cik    : Debit Cikande m³/s (dari sensor)
        trend_1h : (reserved)

    Returns:
        dict dengan arrival_hours, arrival_text, breakdown per segmen, celerity, dll.
    """
    method = "Q/A Kinematic Wave"
    method_jas = "sensor"
    method_cik = "sensor"

    # ── Segmen 1: Jasinga → Cikande ─────────────────────────────────────────
    # Prinsip: gunakan max(celerity_sensor, celerity_empiris).
    # Gelombang banjir TIDAK MUNGKIN lebih lambat dari nilai referensi empiris
    # untuk TMA yang ada. max() menangkap SEMUA kasus anomali sensor:
    #   - TMA tinggi tapi Q rendah (bug lama)  → empiris mendominasi
    #   - TMA sangat rendah, Q juga rendah     → empiris mendominasi (bug baru)
    #   - Q dan TMA sesuai kondisi banjir nyata → sensor mendominasi
    if tma_jas > 0 and q_jas > 0:
        c1_sensor = _celerity(q_jas, tma_jas, LEBAR_JASINGA_M)
        c1_emp    = _empirical_celerity_jas(tma_jas, status)
        c1        = max(c1_sensor, c1_emp)
        v1_raw    = q_jas / (LEBAR_JASINGA_M * tma_jas)
        if c1 > c1_sensor + 0.01:
            method_jas = "empiris"
            logger.info(
                f"[HYD] Seg1: empiris mendominasi (cel_sensor={c1_sensor:.3f} < "
                f"cel_emp={c1_emp:.3f} m/s) untuk TMA={tma_jas}m Q={q_jas:.2f}m3/s"
            )
        else:
            logger.debug(
                f"[HYD] Seg1 Jas→Cik: Q={q_jas:.2f}m3/s TMA={tma_jas:.3f}m "
                f"V={v1_raw:.3f}m/s Cel={c1:.3f}m/s"
            )
    else:
        c1 = _empirical_celerity_jas(tma_jas, status)
        method_jas = "empiris"
        logger.warning(f"[HYD] Data Jasinga tidak lengkap (Q={q_jas}, TMA={tma_jas}) → pakai empiris c1={c1:.3f}")

    t1 = _segment_time_hours(DIST_JAS_CIK_M, c1)

    # ── Segmen 2: Cikande → Pasirampo ───────────────────────────────────────
    if tma_cik > 0 and q_cik > 0:
        c2_sensor = _celerity(q_cik, tma_cik, LEBAR_CIKANDE_M)
        c2_emp    = _empirical_celerity_cik(tma_cik, status)
        c2        = max(c2_sensor, c2_emp)
        v2_raw    = q_cik / (LEBAR_CIKANDE_M * tma_cik)
        if c2 > c2_sensor + 0.01:
            method_cik = "empiris"
            logger.info(
                f"[HYD] Seg2: empiris mendominasi (cel_sensor={c2_sensor:.3f} < "
                f"cel_emp={c2_emp:.3f} m/s) untuk TMA={tma_cik}m Q={q_cik:.2f}m3/s"
            )
        else:
            logger.debug(
                f"[HYD] Seg2 Cik→Pas: Q={q_cik:.2f}m3/s TMA={tma_cik:.3f}m "
                f"V={v2_raw:.3f}m/s Cel={c2:.3f}m/s"
            )
    else:
        c2 = _empirical_celerity_cik(tma_cik, status)
        method_cik = "empiris"
        logger.warning(f"[HYD] Data Cikande tidak lengkap (Q={q_cik}, TMA={tma_cik}) → pakai empiris c2={c2:.3f}")

    t2 = _segment_time_hours(DIST_CIK_PASIR_M, c2)

    # Tentukan label metode berdasarkan sumber yang digunakan
    if method_jas == "empiris" and method_cik == "empiris":
        method = "Empiris (Laporan Verifikasi Hidrologi)"
    elif method_jas == "empiris":
        method = "Q/A + Empiris Jasinga"
    elif method_cik == "empiris":
        method = "Q/A + Empiris Cikande"
    else:
        method = "Kinematic Wave Q/A · Sungai Cidurian"

    # ── Total & Format ───────────────────────────────────────────────────────
    total      = t1 + t2
    hours_int  = int(total)
    mins_int   = int((total - hours_int) * 60)

    if hours_int == 0:
        time_str = f"{mins_int} menit"
    elif mins_int == 0:
        time_str = f"{hours_int} jam"
    else:
        time_str = f"{hours_int} jam {mins_int} menit"

    arrival_text = f"Air dari Hulu Jasinga diperkirakan tiba di Pasirampo dalam ± {time_str}"

    th = THRESHOLDS_PASIRAMPO.get(status, THRESHOLDS_PASIRAMPO["NORMAL"])
    return {
        "arrival_hours":          round(total, 2),
        "arrival_hours_jas_cik":  round(t1, 2),
        "arrival_hours_cik_pas":  round(t2, 2),
        "arrival_minutes":        int(total * 60),
        "arrival_text":           arrival_text,
        "celerity_jas_kmh":       round(c1 * 3.6, 2),
        "celerity_cik_kmh":       round(c2 * 3.6, 2),
        "celerity_jas_ms":        round(c1, 3),
        "celerity_cik_ms":        round(c2, 3),
        "dist_jas_cik_km":        round(DIST_JAS_CIK_M / 1000, 1),   # dari konstanta, bukan hardcode
        "dist_cik_pas_km":        round(DIST_CIK_PASIR_M / 1000, 1), # dari konstanta, bukan hardcode
        "dist_total_km":          DIST_TOTAL_KM,
        "method":                 method,
        "status_color":           th["color"],
        "status_emoji":           th["emoji"],
    }


# ── Helpers ───────────────────────────────────────────────────────────────────
def get_status_info(status: str) -> dict:
    """Metadata lengkap untuk satu status."""
    th = THRESHOLDS.get(status, THRESHOLDS["NORMAL"])
    labels = {"NORMAL": "Normal", "SIAGA": "Siaga", "WASPADA": "Waspada", "AWAS": "AWAS!"}
    return {
        "code":     status,
        "label":    labels.get(status, status),
        "color":    th["color"],
        "emoji":    th["emoji"],
        "tma_min":  th["min"],
        "tma_max":  th["max"],
        "priority": STATUS_PRIORITY.index(status) if status in STATUS_PRIORITY else 0,
    }


def classify_tma(tma_meter: float) -> str:
    """Klasifikasi TMA Cikande ke status BBWS."""
    for status, th in THRESHOLDS.items():
        if th["min"] <= tma_meter <= th["max"]:
            return status
    return "AWAS"


def classify_tma_jasinga(tma_meter: float) -> str:
    """Klasifikasi TMA Jasinga ke status BBWS."""
    for status, th in THRESHOLDS_JASINGA.items():
        if th["min"] <= tma_meter <= th["max"]:
            return status
    return "AWAS"


def is_status_elevated(status: str) -> bool:
    return STATUS_PRIORITY.index(status) >= STATUS_PRIORITY.index("SIAGA")


def status_changed_up(old_status: str, new_status: str) -> bool:
    """True jika status naik → trigger notifikasi Telegram."""
    old_i = STATUS_PRIORITY.index(old_status) if old_status in STATUS_PRIORITY else 0
    new_i = STATUS_PRIORITY.index(new_status) if new_status in STATUS_PRIORITY else 0
    return new_i > old_i
