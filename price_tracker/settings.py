"""Environment-backed settings shared by the tracker modules."""

import os
from pathlib import Path


def load_local_env(env_file: Path) -> None:
    """Load simple KEY=VALUE entries without overriding process environment."""
    if not env_file.is_file():
        return

    with env_file.open(encoding="utf-8-sig") as settings_file:
        for line in settings_file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            name, value = line.split("=", maxsplit=1)
            name = name.strip()
            value = value.strip()
            if name.startswith("export "):
                name = name[len("export "):].strip()
            if not name.isidentifier():
                continue

            if value.startswith(("\"", "'")):
                closing_quote = value.find(value[0], 1)
                if closing_quote != -1:
                    value = value[1:closing_quote]
            else:
                value = value.split("#", maxsplit=1)[0].strip()

            os.environ.setdefault(name, value)


# Resolve .env relative to this project, not the shell's current directory.
load_local_env(Path(__file__).resolve().parents[1] / ".env")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
RAW_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
DEFAULT_CHAT_ID = str(RAW_CHAT_ID).strip().replace('"', "").replace("'", "")
DB_FILE = "products.json"
