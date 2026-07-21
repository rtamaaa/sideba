"""
SIDEBA — src/bot/notifier.py
Notifikasi Telegram saat status banjir berubah naik atau melewati cooldown.
"""

import os
import asyncio
import logging
from datetime import datetime
from typing import Optional
from dotenv import load_dotenv
import telegram
from telegram import Bot
from telegram.error import TelegramError

load_dotenv()
logger = logging.getLogger("sideba.bot")

def _get_runtime_config() -> tuple[bool, str, str, int]:
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    cooldown = int(os.getenv("TELEGRAM_COOLDOWN_MINUTES", "30"))
    enabled = os.getenv("TELEGRAM_ENABLED", "false").lower() == "true"
    if enabled:
        return True, bot_token, chat_id, cooldown
    return bool(bot_token and chat_id), bot_token, chat_id, cooldown


BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID",   "")
ENABLED   = os.getenv("TELEGRAM_ENABLED", "false").lower() == "true"
COOLDOWN  = int(os.getenv("TELEGRAM_COOLDOWN_MINUTES", 30))

_STATUS_EMOJIS = {
    "NORMAL":  "🟢", "SIAGA":   "🟡",
    "WASPADA": "🔴", "AWAS":    "🚨",
}
_STATUS_LABELS = {
    "NORMAL":  "Normal",      "SIAGA":   "Siaga",
    "WASPADA": "Waspada",     "AWAS":    "⚠️ AWAS — BAHAYA BANJIR",
}

_last_status: Optional[str]      = None
_last_time:   Optional[datetime] = None


def _build_message(prediction: dict, arrival: dict, weather: dict) -> str:
    status     = prediction.get("status", "NORMAL")
    emoji      = _STATUS_EMOJIS.get(status, "❓")
    label      = _STATUS_LABELS.get(status, status)
    tma        = prediction.get("tma_prediksi", 0.0)
    conf       = prediction.get("confidence", 0.0)
    arr_txt    = arrival.get("arrival_text", "—")
    arr_h1     = arrival.get("arrival_hours_jas_cik", "—")
    arr_h2     = arrival.get("arrival_hours_cik_pas", "—")
    cel1       = arrival.get("celerity_jas_kmh", "—")
    cel2       = arrival.get("celerity_cik_kmh", "—")
    # Support both flat dict (scheduler) and nested dict (simulasi)
    if isinstance(weather.get("pasirampo"), dict):
        w = weather.get("pasirampo", {})
    else:
        w = weather
    suhu       = w.get("temperature", "—")
    hujan      = w.get("rainfall", w.get("rainfall_mm", 0))
    desc       = w.get("weather_desc", "—")
    now_str    = datetime.now().strftime("%d %b %Y %H:%M WIB")

    lines = [
        f"{emoji} *PERINGATAN BANJIR CIDURIAN*",
        f"_{now_str}_",
        "",
        f"🌊 *Status:* `{label}`",
        f"📏 *TMA Prediksi Pasirampo:* `{tma:.2f} m`",
        f"🤖 *Kepercayaan RF Classifier:* `{conf*100:.1f}%`",
        "",
        f"⏱️ *Estimasi Tiba di Pasirampo:*",
        f"   {arr_txt}",
        f"   Jas→Cik: `{arr_h1} jam` (celerity `{cel1} km/h`)",
        f"   Cik→Pas: `{arr_h2} jam` (celerity `{cel2} km/h`)",
        "",
        f"🌤️ *Cuaca Pasirampo:*",
        f"   🌡️ `{suhu}°C`  💧 `{hujan} mm/3jam`  — {desc}",
        "",
        f"━━━━━━━━━━━━━━━━━━━━",
        f"📡 SIDEBA · Sungai Cidurian",
        f"🔗 Dashboard: http://localhost:8000",
    ]
    if status == "AWAS":
        lines.insert(2, "⚠️ *SEGERA EVAKUASI — BANJIR BAHAYA TINGGI!* ⚠️")
        lines.insert(3, "")
    return "\n".join(lines)


class TelegramNotifier:
    def __init__(self):
        self._bot: Optional[Bot] = None
        self._chat_id: str = ""
        self._enabled: bool = False
        self._reload_config()

    def _reload_config(self) -> None:
        enabled, bot_token, chat_id, cooldown = _get_runtime_config()
        self._enabled = enabled
        self._chat_id = chat_id
        self._cooldown = cooldown
        self._bot = None
        if self._enabled and bot_token:
            try:
                self._bot = Bot(token=bot_token)
                logger.info("[BOT] Telegram Bot aktif")
            except Exception as e:
                logger.error(f"[BOT] Gagal init: {e}")
        else:
            logger.info("[BOT] Telegram DISABLED")

    async def send(self, text: str, force: bool = False) -> bool:
        self._reload_config()
        enabled, bot_token, chat_id, _ = _get_runtime_config()
        if not bot_token or not chat_id:
            return False
        if not enabled and not force:
            return False
        if self._bot is None:
            self._bot = Bot(token=bot_token)
        try:
            await self._bot.send_message(chat_id=chat_id, text=text, parse_mode="Markdown")
            logger.info(f"[BOT] Pesan terkirim → {chat_id}")
            return True
        except TelegramError as e:
            logger.error(f"[BOT] Error: {e}")
            return False

    async def notify_if_needed(self, prediction: dict, arrival: dict, weather: dict, force: bool = False) -> bool:
        global _last_status, _last_time

        self._reload_config()
        enabled, _, _, cooldown = _get_runtime_config()
        if not enabled and not force:
            return False
        if self._bot is None:
            bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
            self._bot = Bot(token=bot_token) if bot_token else None
            if self._bot is None:
                return False

        from src.engine.hydraulics import STATUS_PRIORITY
        new_status = prediction.get("status", "NORMAL")
        now        = datetime.now()

        if force:
            # Simulasi: kirim langsung tanpa cek cooldown/eskalasi
            msg = _build_message(prediction, arrival, weather)
            ok  = await self.send(msg, force=True)
            if ok:
                _last_status = new_status
                _last_time   = now
            return ok

        old_i = STATUS_PRIORITY.index(_last_status) if _last_status in STATUS_PRIORITY else 0
        new_i = STATUS_PRIORITY.index(new_status)   if new_status in STATUS_PRIORITY else 0

        should_send = False
        if new_i > old_i:
            should_send = True
        elif new_i > 0:
            if _last_time is None or (now - _last_time).total_seconds() >= cooldown * 60:
                should_send = True

        if not should_send:
            return False

        msg = _build_message(prediction, arrival, weather)
        ok  = await self.send(msg, force=force)
        if ok:
            _last_status = new_status
            _last_time   = now
        return ok


_notifier: Optional[TelegramNotifier] = None


def get_notifier() -> TelegramNotifier:
    global _notifier
    if _notifier is None:
        _notifier = TelegramNotifier()
    return _notifier


def fire_notify(prediction: dict, arrival: dict, weather: dict, force: bool = False) -> None:
    """Fire-and-forget dari sync context. force=True untuk simulasi (bypass cooldown)."""
    async def _run():
        await get_notifier().notify_if_needed(prediction, arrival, weather, force=force)
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.ensure_future(_run())
        else:
            loop.run_until_complete(_run())
    except RuntimeError:
        asyncio.run(_run())


async def send_notification(prediction: dict, arrival: dict, weather: dict, force: bool = False) -> bool:
    """Kirim notifikasi Telegram dengan konfigurasi runtime terbaru."""
    return await get_notifier().notify_if_needed(prediction, arrival, weather, force=force)
