"""
SIDEBA — src/fetcher/bmkg_fetcher.py
Prakiraan cuaca BMKG untuk Jasinga, Cikande, dan Pasirampo.
- ADM4 codes dari penelitian eksisting (BmkgFetcher.php)
- Cache lokal 30 menit
- Parsing curah hujan (mm/3jam) untuk digunakan sebagai fitur ML
"""

import os
import json
import logging
import time
import requests
import urllib3
from datetime import datetime
from typing import Optional
from pathlib import Path
from dotenv import load_dotenv

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
load_dotenv()

logger = logging.getLogger("sideba.bmkg")

# ── Konstanta ──────────────────────────────────────────────────────────────────
BMKG_BASE_URL    = os.getenv("BMKG_BASE_URL", "https://api.bmkg.go.id/publik/prakiraan-cuaca")
ADM4_JASINGA     = os.getenv("BMKG_ADM4_JASINGA",   "32.01.19.2005")
ADM4_PASIRAMPO   = os.getenv("BMKG_ADM4_PASIRAMPO", "36.03.06.2001")
ADM4_CIKANDE     = os.getenv("BMKG_ADM4_CIKANDE",   "36.04.15.2001")
CACHE_TTL        = int(os.getenv("BMKG_CACHE_TTL",  1800))   # 30 menit
TIMEOUT          = int(os.getenv("API_TIMEOUT",      15))
RETRY_COUNT      = int(os.getenv("API_RETRY_COUNT",  3))
CACHE_DIR        = Path("storage/cache")


# ── Cache Helpers ──────────────────────────────────────────────────────────────
def _cache_path(adm4: str) -> Path:
    safe = adm4.replace(".", "_")
    return CACHE_DIR / f"bmkg_{safe}.json"


def _read_cache(adm4: str) -> Optional[dict]:
    p = _cache_path(adm4)
    if not p.exists():
        return None
    age = time.time() - p.stat().st_mtime
    if age > CACHE_TTL:
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_cache(adm4: str, data: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _cache_path(adm4).write_text(
        json.dumps(data, ensure_ascii=False),
        encoding="utf-8"
    )


# ── Core Fetch ─────────────────────────────────────────────────────────────────
def _fetch_bmkg(adm4: str) -> Optional[dict]:
    """Mengambil data BMKG untuk satu kode ADM4. Return dict mentah atau None."""
    cached = _read_cache(adm4)
    if cached:
        cached["from_cache"] = True
        return cached

    url = f"{BMKG_BASE_URL}?adm4={adm4}"
    for attempt in range(1, RETRY_COUNT + 1):
        try:
            resp = requests.get(
                url,
                timeout=TIMEOUT,
                verify=False,
                headers={"User-Agent": "SIDEBA/1.0"},
            )
            resp.raise_for_status()
            payload = resp.json()

            if not isinstance(payload, dict) or "data" not in payload:
                logger.warning(f"[BMKG:{adm4}] Respons tidak punya key 'data'.")
                return None

            result = {
                "status":     "success",
                "adm4":       adm4,
                "lokasi":     payload.get("lokasi", {}),
                "data":       payload["data"],
                "from_cache": False,
                "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            _write_cache(adm4, result)
            return result

        except requests.exceptions.RequestException as exc:
            logger.warning(f"[BMKG:{adm4}] Percobaan {attempt}/{RETRY_COUNT} gagal: {exc}")

    logger.error(f"[BMKG:{adm4}] Semua percobaan gagal.")
    return None


# ── Parser Slot Terdekat ───────────────────────────────────────────────────────
def _get_closest_slot(data: dict) -> Optional[dict]:
    """
    Mencari slot prakiraan cuaca terdekat dengan waktu sistem saat ini.
    Struktur BMKG: data[0]['cuaca'] = list of list of dict
    """
    cuaca_groups = (data.get("data") or [{}])[0].get("cuaca", [])
    now          = datetime.now().timestamp()
    closest      = None
    min_diff     = float("inf")

    for group in cuaca_groups:
        for item in group:
            dt_str = item.get("local_datetime") or item.get("utc_datetime")
            if not dt_str:
                if closest is None:
                    closest = item
                continue
            try:
                dt   = datetime.strptime(dt_str[:19], "%Y-%m-%d %H:%M:%S")
                diff = abs(now - dt.timestamp())
                if diff < min_diff:
                    min_diff = diff
                    closest  = item
            except ValueError:
                continue

    return closest


# ── Formatter ──────────────────────────────────────────────────────────────────
_EMPTY_WEATHER = {
    "temperature": None, "humidity": None, "rainfall": None,
    "wind_speed": None,  "wind_dir": None, "visibility": None,
    "weather_code": None,"weather_desc": "N/A", "weather_en": "N/A",
    "icon": None, "cloud_cover": None, "local_time": None,
    "lokasi": {}, "from_cache": False, "fetched_at": None,
}


def _format_slot(slot: Optional[dict], meta: dict) -> dict:
    """Mengubah slot mentah BMKG menjadi dict terstandar dashboard."""
    if not slot:
        return _EMPTY_WEATHER.copy()

    return {
        "temperature":  slot.get("t"),
        "humidity":     slot.get("hu"),
        "rainfall":     float(slot.get("tp", 0) or 0),   # mm/3jam
        "wind_speed":   slot.get("ws"),
        "wind_dir":     slot.get("wd"),
        "visibility":   slot.get("vs_text"),
        "weather_code": slot.get("weather"),
        "weather_desc": slot.get("weather_desc", "N/A"),
        "weather_en":   slot.get("weather_desc_en", "N/A"),
        "icon":         slot.get("image"),
        "cloud_cover":  slot.get("tcc"),
        "local_time":   slot.get("local_datetime"),
        "lokasi":       meta.get("lokasi", {}),
        "from_cache":   meta.get("from_cache", False),
        "fetched_at":   meta.get("fetched_at"),
    }


# ── Public API ──────────────────────────────────────────────────────────────────
class BmkgFetcher:
    """
    Fetches BMKG weather forecasts for Jasinga, Cikande, Pasirampo.

    Usage:
        bmkg = BmkgFetcher()
        weather = bmkg.fetch_all()
        # weather['jasinga']['rainfall']  →  float mm/3jam
    """

    def fetch_location(self, adm4: str) -> dict:
        """Fetch satu lokasi, return dict terformat."""
        raw = _fetch_bmkg(adm4)
        if not raw or raw.get("status") != "success":
            logger.error(f"[BMKG] Gagal fetch adm4={adm4}")
            return _EMPTY_WEATHER.copy()
        slot = _get_closest_slot(raw)
        return _format_slot(slot, raw)

    def fetch_jasinga(self) -> dict:
        return self.fetch_location(ADM4_JASINGA)

    def fetch_pasirampo(self) -> dict:
        return self.fetch_location(ADM4_PASIRAMPO)

    def fetch_cikande(self) -> dict:
        return self.fetch_location(ADM4_CIKANDE)

    def fetch_all(self) -> dict:
        """
        Fetch semua 3 lokasi sekaligus.

        Returns:
            dict: {
                'jasinga':   {temperature, humidity, rainfall, ...},
                'cikande':   {...},
                'pasirampo': {...}
            }
        """
        return {
            "jasinga":   self.fetch_jasinga(),
            "cikande":   self.fetch_cikande(),
            "pasirampo": self.fetch_pasirampo(),
        }

    def get_rainfall_mm(self, adm4: str) -> float:
        """Shortcut: ambil hanya nilai curah hujan (mm/3jam) untuk fitur ML."""
        data = self.fetch_location(adm4)
        return float(data.get("rainfall") or 0.0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    bmkg = BmkgFetcher()
    result = bmkg.fetch_all()
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
