"""Read and write the JSON watchlist used by the scheduled tracker."""

import json
import os

from price_tracker.settings import DB_FILE


def load_products():
    """Load products from the configured JSON file, or return an empty list."""
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r") as product_file:
                return json.load(product_file)
        except Exception:
            return []
    return []


def save_products(products):
    """Persist the current product list in a readable JSON format."""
    with open(DB_FILE, "w") as product_file:
        json.dump(products, product_file, indent=2)
