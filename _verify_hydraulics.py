"""Verifikasi end-to-end perhitungan hydraulics: jarak, celerity, dan arrival time."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from src.engine.hydraulics import (
    calculate_arrival,
    DIST_JAS_CIK_M, DIST_CIK_PASIR_M, DIST_TOTAL_KM,
    LEBAR_JASINGA_M, LEBAR_CIKANDE_M,
    _celerity, _empirical_celerity_jas, _empirical_celerity_cik,
)

SEP = "=" * 55

def show(label, r, expected_total=None):
    seg1 = r["arrival_hours_jas_cik"]
    seg2 = r["arrival_hours_cik_pas"]
    total = r["arrival_hours"]
    c1_kmh = r["celerity_jas_kmh"]
    c2_kmh = r["celerity_cik_kmh"]
    d1 = r["dist_jas_cik_km"]
    d2 = r["dist_cik_pas_km"]
    met = r["method"]

    print(f"\n{SEP}")
    print(f"  {label}")
    print(SEP)
    print(f"  Seg1 Jas→Cik  : {seg1:.2f} jam | {c1_kmh} km/h | {d1} km")
    print(f"  Seg2 Cik→Pas  : {seg2:.2f} jam | {c2_kmh} km/h | {d2} km")
    print(f"  TOTAL         : {total:.2f} jam", end="")
    if expected_total is not None:
        diff = abs(total - expected_total)
        ok = "✅" if diff <= 0.5 else "❌"
        print(f"  (laporan: {expected_total} jam, selisih: {diff:.2f} jam {ok})", end="")
    print()
    print(f"  Metode        : {met}")

    # Cek konsistensi jarak: t = d / (c_kmh * 1000/3600)
    c1_ms = r["celerity_jas_ms"]
    c2_ms = r["celerity_cik_ms"]
    t1_calc = (DIST_JAS_CIK_M / c1_ms) / 3600
    t2_calc = (DIST_CIK_PASIR_M / c2_ms) / 3600
    t1_ok = "✅" if abs(t1_calc - seg1) < 0.01 else f"❌ hitung ulang={t1_calc:.2f}"
    t2_ok = "✅" if abs(t2_calc - seg2) < 0.01 else f"❌ hitung ulang={t2_calc:.2f}"
    print(f"  Verif d/c Seg1: d={DIST_JAS_CIK_M}m / c={c1_ms}m/s = {t1_calc:.2f} jam {t1_ok}")
    print(f"  Verif d/c Seg2: d={DIST_CIK_PASIR_M}m / c={c2_ms}m/s = {t2_calc:.2f} jam {t2_ok}")


print(SEP)
print(f"  KONSTANTA JARAK")
print(SEP)
print(f"  DIST_JAS_CIK_M  = {DIST_JAS_CIK_M:,} m = {DIST_JAS_CIK_M/1000} km")
print(f"  DIST_CIK_PASIR_M = {DIST_CIK_PASIR_M:,} m = {DIST_CIK_PASIR_M/1000} km")
print(f"  DIST_TOTAL_KM   = {DIST_TOTAL_KM} km")
print(f"  Lebar Jasinga   = {LEBAR_JASINGA_M} m")
print(f"  Lebar Cikande   = {LEBAR_CIKANDE_M} m")

# 1 — Kondisi aktual dari screenshot (Normal rendah)
r1 = calculate_arrival("NORMAL", tma_jas=0.07, tma_cik=1.11, q_jas=1.064, q_cik=7.997)
show("KONDISI AKTUAL (screenshot): Normal, TMA_jas=0.07m Q_jas=1.064, TMA_cik=1.11m Q_cik=7.997", r1)

# 2 — Referensi laporan Normal
r2 = calculate_arrival("NORMAL", tma_jas=0.27, tma_cik=0.66, q_jas=5.81, q_cik=4.08)
show("REFERENSI LAPORAN Normal (Q_jas=5.81 TMA_jas=0.27 | Q_cik=4.08 TMA_cik=0.66)", r2, expected_total=11.0)

# 3 — Referensi laporan Waspada
r3 = calculate_arrival("WASPADA", tma_jas=0.39, tma_cik=4.00, q_jas=10.59, q_cik=62.02)
show("REFERENSI LAPORAN Waspada (Q_jas=10.59 TMA_jas=0.39 | Q_cik=62.02 TMA_cik=4.0)", r3, expected_total=6.94)

# 4 — Kasus bug lama (TMA Cikande=6m, Q=6.5)
r4 = calculate_arrival("AWAS", tma_jas=2.0, tma_cik=6.0, q_jas=9.2, q_cik=6.5)
show("KASUS BUG LAMA: TMA_cik=6m Q_cik=6.5 (sebelumnya 56.2 jam SALAH)", r4)

print(f"\n{SEP}")
print("  SELESAI")
print(SEP)
