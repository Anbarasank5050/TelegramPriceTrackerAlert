"""Tests for local environment-file loading and process-variable precedence."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from price_tracker.settings import load_local_env


class LocalEnvironmentTests(unittest.TestCase):
    def test_loads_simple_values_and_quoted_values(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "# local Telegram settings\n"
                "TELEGRAM_BOT_TOKEN=test-token\n"
                'TELEGRAM_CHAT_ID="test-chat-id" # inline comment\n'
                "export TRACKER_MODE=local\n",
                encoding="utf-8",
            )

            with patch.dict(os.environ, {}, clear=True):
                load_local_env(env_file)
                self.assertEqual(os.environ["TELEGRAM_BOT_TOKEN"], "test-token")
                self.assertEqual(os.environ["TELEGRAM_CHAT_ID"], "test-chat-id")
                self.assertEqual(os.environ["TRACKER_MODE"], "local")

    def test_existing_process_environment_takes_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "TELEGRAM_BOT_TOKEN=file-token\n",
                encoding="utf-8",
            )

            with patch.dict(
                os.environ,
                {"TELEGRAM_BOT_TOKEN": "process-token"},
                clear=True,
            ):
                load_local_env(env_file)
                self.assertEqual(
                    os.environ["TELEGRAM_BOT_TOKEN"],
                    "process-token",
                )


if __name__ == "__main__":
    unittest.main()
