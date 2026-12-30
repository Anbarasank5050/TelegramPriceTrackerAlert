"""Shared parsing, URL, offer, and Telegram-formatting helpers."""

import re

import requests


def escape_markdown(text: str) -> str:
    """Escape Telegram Markdown characters in user- or site-provided text."""
    escape_chars = r"_*`[]()"
    return re.sub(r"([%s])" % re.escape(escape_chars), r"\\\1", str(text))


def clean_price(text: str) -> float:
    """Convert a displayed price into a number, using zero when unavailable."""
    if not text:
        return 0.0
    cleaned = re.sub(r"[^\d.]", "", text).rstrip(".")
    if cleaned.count(".") > 1:
        parts = cleaned.split(".")
        cleaned = f"{parts[0]}.{parts[1]}"
    try:
        return float(cleaned)
    except Exception:
        return 0.0


def resolve_url(url: str) -> str:
    """Follow a shortened product link when the server supports HEAD requests."""
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        }
        response = requests.head(
            url, allow_redirects=True, timeout=15, headers=headers
        )
        return response.url if response.url else url
    except Exception:
        return url


def clean_flipkart_url(url: str) -> str:
    """Resolve Flipkart short links while leaving regular product URLs intact."""
    if "dl.flipkart.com" in url or "fkrt.it" in url:
        return resolve_url(url)
    return url


def extract_asin(url: str):
    """Find an Amazon ASIN in either a standard product or short URL."""
    match = re.search(r"/(?:dp|gp/product|d)/([A-Z0-9]{10})", url)
    if match:
        return match.group(1)
    match = re.search(r"[?&]asin=([A-Z0-9]{10})", url)
    return match.group(1) if match else None


def clean_and_deduplicate_offers(raw_offers):
    """Discard generic offer copy and remove entries contained in longer ones."""
    blacklist = [
        "partner offers",
        "get gst invoice",
        "sign up for free",
        "best value for you",
        "view plans",
        "terms & conditions",
        "terms and conditions",
        "credit card • cashback",
        "instant loan",
        "bank offers",
        "emi offers",
        "apply for card",
    ]

    cleaned_pool = []
    for offer in raw_offers:
        cleaned = re.sub(r"[\s.…]+$", "", str(offer)).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        lower_cleaned = cleaned.lower()
        if any(term in lower_cleaned for term in blacklist):
            continue
        if len(cleaned) > 6:
            cleaned_pool.append(cleaned)

    final_offers = []
    for offer in cleaned_pool:
        is_substring = any(
            offer != other and offer.lower() in other.lower()
            for other in cleaned_pool
        )
        if not is_substring and offer not in final_offers:
            final_offers.append(offer)

    return final_offers


def format_offers_block(offers):
    """Choose representative bank and EMI offers for Telegram notifications."""
    if not offers:
        return ""

    bank_pick = None
    emi_pick = None

    for offer in offers:
        lower_offer = offer.lower()
        if offer.startswith("EMI:") or "/m" in lower_offer:
            if not emi_pick:
                emi_pick = offer
        elif not bank_pick and not any(
            term in lower_offer for term in ["upi", "bhim", "gst", "partner"]
        ):
            bank_pick = offer

    if not bank_pick and offers:
        for offer in offers:
            if not offer.startswith("EMI:"):
                bank_pick = offer
                break

    lines = []
    if bank_pick:
        clean_bank = escape_markdown(bank_pick[:60].strip())
        lines.append(f"   💳 *Bank:* {clean_bank}")
    if emi_pick:
        clean_emi = escape_markdown(emi_pick[:60].strip())
        lines.append(f"   💳 *EMI:* {clean_emi}")

    return "\n" + "\n".join(lines) if lines else ""
