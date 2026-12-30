"""Environment-backed settings shared by the tracker modules."""

import os

from dotenv import load_dotenv

# Load local development settings; existing environment variables take priority.
load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
RAW_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
DEFAULT_CHAT_ID = str(RAW_CHAT_ID).strip().replace('"', "").replace("'", "")
DB_FILE = "products.json"
