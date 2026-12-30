"""Telegram delivery and parsing of GitHub repository-dispatch commands."""

import json
import os

import requests

from price_tracker.settings import BOT_TOKEN, DEFAULT_CHAT_ID


def send_telegram(text: str, target_chat_id: str = None):
    """Send a Markdown message to a command sender or the default chat."""
    chat = str(target_chat_id).strip() if target_chat_id else DEFAULT_CHAT_ID
    if not BOT_TOKEN or not chat:
        print("Missing Telegram bot token or chat ID!")
        return

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }
    try:
        response = requests.post(url, json=payload, timeout=20)
        print(f"Telegram status: {response.status_code} sent to {chat}")
        if response.status_code != 200:
            print(f"Telegram error response: {response.text}")
    except Exception as error:
        print(f"Failed to send Telegram message: {error}")


def get_incoming_command():
    """Read command text and chat ID from the current GitHub event payload."""
    event_path = os.getenv("GITHUB_EVENT_PATH")
    if not event_path or not os.path.exists(event_path):
        return None, None
    try:
        with open(event_path, "r") as event_file:
            data = json.load(event_file)
            client_payload = data.get("client_payload", {})
            chat_id = str(client_payload.get("chat_id", "")).strip()
            text = client_payload.get("text", "")
            return chat_id, text
    except Exception:
        return None, None
