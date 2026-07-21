import asyncio
import importlib
import os
import unittest
from unittest.mock import patch


class TelegramNotifierTests(unittest.TestCase):
    def test_get_notifier_reads_latest_env_values(self):
        import src.bot.notifier as notifier

        with patch.dict(os.environ, {
            "TELEGRAM_ENABLED": "true",
            "TELEGRAM_BOT_TOKEN": "old-token",
            "TELEGRAM_CHAT_ID": "old-chat",
            "TELEGRAM_COOLDOWN_MINUTES": "30",
        }, clear=False):
            importlib.reload(notifier)

        with patch.dict(os.environ, {
            "TELEGRAM_ENABLED": "true",
            "TELEGRAM_BOT_TOKEN": "new-token",
            "TELEGRAM_CHAT_ID": "new-chat",
            "TELEGRAM_COOLDOWN_MINUTES": "30",
        }, clear=False):
            notifier._notifier = None

            class DummyBot:
                def __init__(self, token):
                    self.token = token

                async def send_message(self, *args, **kwargs):
                    return None

            with patch("src.bot.notifier.Bot", side_effect=DummyBot) as bot_cls:
                notifier.get_notifier()
                self.assertEqual(bot_cls.call_args.kwargs["token"], "new-token")

    def test_force_notification_bypasses_disabled_flag(self):
        import src.bot.notifier as notifier

        notifier._notifier = None
        with patch.dict(os.environ, {
            "TELEGRAM_ENABLED": "false",
            "TELEGRAM_BOT_TOKEN": "sim-token",
            "TELEGRAM_CHAT_ID": "sim-chat",
            "TELEGRAM_COOLDOWN_MINUTES": "30",
        }, clear=False):
            class DummyBot:
                def __init__(self, token):
                    self.token = token

                async def send_message(self, *args, **kwargs):
                    return None

            with patch("src.bot.notifier.Bot", side_effect=DummyBot) as bot_cls:
                sent = asyncio.run(notifier.send_notification(
                    {"status": "WASPADA", "tma_prediksi": 3.2, "confidence": 0.8},
                    {"arrival_text": "3 jam", "arrival_hours_jas_cik": "2", "arrival_hours_cik_pas": "3", "celerity_jas_kmh": "6", "celerity_cik_kmh": "5"},
                    {"pasirampo": {"temperature": 28, "rainfall": 50, "weather_desc": "Simulasi"}},
                    force=True,
                ))
                self.assertTrue(sent)
                self.assertEqual(bot_cls.call_args.kwargs["token"], "sim-token")


if __name__ == "__main__":
    unittest.main()
