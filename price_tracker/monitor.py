"""Scheduled price and availability checks for the saved watchlist."""

from price_tracker.common import escape_markdown, format_offers_block
from price_tracker.scrapers import scrape_item
from price_tracker.telegram import send_telegram


def check_routine_price_drops(page, products):
    """Check each product and send alerts for price or availability changes."""
    modified = False
    alerts_triggered = 0

    for item in products:
        platform, title, current_price, offers, in_stock, resolved_url = (
            scrape_item(page, item["url"])
        )
        if resolved_url != item["url"]:
            item["url"] = resolved_url
            modified = True

        if current_price <= 0:
            continue

        previous_price = item.get("last_price", 0.0)
        target_price = item.get("target_price", 0.0)
        was_in_stock = item.get("in_stock", True)
        offers_message = format_offers_block(offers)

        if in_stock != was_in_stock:
            modified = True

        if not was_in_stock and in_stock:
            alerts_triggered += 1
            send_telegram(
                f"🔥 *BACK IN STOCK ALERT!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• Current Price: *₹{current_price:,.0f}*\n"
                f"• Target Price: ₹{target_price:,.0f}\n\n"
                f"Item is now available!"
                f"{offers_message}\n\n"
                f"[Buy Now on {platform}]({item['url']})"
            )

        elif in_stock and current_price <= target_price and previous_price > target_price:
            alerts_triggered += 1
            send_telegram(
                f"🎯 *TARGET PRICE REACHED!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• Current Price: *₹{current_price:,.0f}*\n"
                f"• Target Price: ₹{target_price:,.0f}\n\n"
                f"🟢 *BELOW TARGET*: Ready to buy!"
                f"{offers_message}\n\n"
                f"[Buy Now on {platform}]({item['url']})"
            )

        elif current_price < previous_price and previous_price > 0:
            alerts_triggered += 1
            drop_difference = previous_price - current_price
            send_telegram(
                f"📉 *Price Drop Alert!*\n\n"
                f"*{escape_markdown(title[:55])}*\n\n"
                f"• New Price: *₹{current_price:,.0f}* "
                f"(-₹{drop_difference:,.0f})\n"
                f"• Your Target: ₹{target_price:,.0f}"
                f"{offers_message}\n\n"
                f"[Open Deal on {platform}]({item['url']})"
            )

        item["in_stock"] = in_stock
        if current_price != previous_price:
            item["last_price"] = current_price
            modified = True

    if alerts_triggered == 0 and len(products) > 0:
        send_telegram(
            "ℹ *Routine Check Complete*: All tracked items checked. "
            "No price drops detected."
        )

    return products, modified
