"""Telegram command handlers for managing the product watchlist."""

from price_tracker.common import escape_markdown, format_offers_block
from price_tracker.settings import DEFAULT_CHAT_ID
from price_tracker.scrapers import scrape_item
from price_tracker.telegram import get_incoming_command, send_telegram


def process_command(page, products):
    """Handle one GitHub-dispatched Telegram command.

    Returns the updated products, whether storage changed, and whether a
    recognized command was handled.
    """
    sender_id, text = get_incoming_command()
    print(f"Received text: '{text}' from sender: '{sender_id}'")

    if not text:
        return products, False, False

    reply_target = sender_id if sender_id else DEFAULT_CHAT_ID
    parts = text.strip().split()
    if not parts:
        return products, False, False
    command = parts[0].lower()

    if command == "/add" and len(parts) >= 3:
        raw_url = parts[1]
        try:
            target_price = float(parts[2])
        except ValueError:
            send_telegram(
                "❌ Target price must be a number. Example:\n"
                "`/add https://... 1500`",
                reply_target,
            )
            return products, False, True

        send_telegram(
            "🔍 Resolving link, checking stock & bank offers...",
            reply_target,
        )
        platform, title, price, offers, in_stock, resolved_url = scrape_item(
            page, raw_url
        )
        new_item = {
            "id": len(products) + 1,
            "url": resolved_url,
            "platform": platform,
            "title": title[:55],
            "last_price": price,
            "target_price": target_price,
            "in_stock": in_stock,
        }
        products.append(new_item)
        clean_title = escape_markdown(new_item["title"])

        stock_badge = "🟢 In Stock" if in_stock else "🔴 Out of Stock"
        price_text = f"₹{price:,.0f}" if price > 0 else "Unavailable"
        offers_message = format_offers_block(offers)

        if not in_stock:
            buy_advice = (
                "\n\n⚠️ *Currently Out of Stock*: Monitoring for restock!"
            )
        elif 0 < price <= target_price:
            buy_advice = "\n\n🟢 *BUY NOW*: Price is below your target!"
        else:
            difference = price - target_price if price > 0 else 0
            buy_advice = (
                f"\n\n⏳ *Active*: Currently +₹{difference:,.0f} above target."
            )

        send_telegram(
            f"✅ *Added to Watchlist!*\n\n"
            f"📦 *Product:* {clean_title}\n"
            f"📊 *Status:* {stock_badge}\n"
            f"💰 *Price:* {price_text} (Target: ₹{target_price:,.0f})\n"
            f"🏬 *Store:* {platform}"
            f"{offers_message}"
            f"{buy_advice}",
            reply_target,
        )
        return products, True, True

    if command == "/list":
        if not products:
            send_telegram(
                "📋 *Your watchlist is empty.*\n"
                "Add an item using:\n`/add <url> <target_price>`",
                reply_target,
            )
        else:
            lines = ["📋 *Watchlist Overview:*"]
            for index, product in enumerate(products, 1):
                product["id"] = index
                safe_title = escape_markdown(product["title"])
                stock_icon = "🟢" if product.get("in_stock", True) else "🔴"
                price_text = (
                    f"₹{product['last_price']:,.0f}"
                    if product["last_price"] > 0
                    else "Unavailable"
                )
                lines.append(
                    f"{stock_icon} *{index}. [{product['platform']}]* "
                    f"{safe_title}\n"
                    f"   • Price: {price_text} | "
                    f"Target: ₹{product['target_price']:,.0f}\n"
                    f"   • [Open Link]({product['url']})"
                )
            lines.append("\n_Send `/status` for live prices & best card deals._")
            send_telegram("\n\n".join(lines), reply_target)
        return products, False, True

    if command in ["/status", "/update", "/check"]:
        if not products:
            send_telegram(
                "📋 Watchlist is empty. Add a product first using `/add`.",
                reply_target,
            )
            return products, False, True

        send_telegram(
            "🔄 *Checking live prices & best offers...",
            reply_target,
        )
        lines = [f"📊 *Watchlist Status ({len(products)} items:*\n"]
        db_modified = False

        for index, item in enumerate(products, 1):
            platform, title, current_price, offers, in_stock, resolved_url = (
                scrape_item(page, item["url"])
            )
            previous_price = item.get("last_price", 0.0)
            target_price = item.get("target_price", 0.0)
            clean_title = escape_markdown(title[:45])

            if resolved_url != item["url"]:
                item["url"] = resolved_url
                db_modified = True

            if current_price > 0 and current_price != previous_price:
                item["last_price"] = current_price
                db_modified = True

            # Stock is persisted even when the price did not change.
            if item.get("in_stock", True) != in_stock:
                db_modified = True
            item["in_stock"] = in_stock

            icon = (
                "🔴"
                if not in_stock
                else ("🟢" if 0 < current_price <= target_price else "⚪")
            )

            if current_price > 0:
                difference = current_price - target_price
                difference_text = (
                    f" | +₹{difference:,.0f}"
                    if difference > 0
                    else " | 🎯 *BELOW TARGET!*"
                )
                price_line = (
                    f"₹{current_price:,.0f} "
                    f"(Target: ₹{target_price:,.0f}{difference_text})"
                )
            else:
                price_line = "Price Unavailable"

            stock_tag = " • *Out of Stock*" if not in_stock else ""
            offers_text = format_offers_block(offers)
            lines.append(
                f"{icon} *{index}. [{platform}]* {clean_title}\n"
                f"   💰 {price_line}{stock_tag}"
                f"{offers_text}\n"
                f"   👉 [View Product]({item['url']})"
            )

        send_telegram("\n\n".join(lines), reply_target)
        return products, db_modified, True

    if command == "/remove" and len(parts) >= 2:
        try:
            target_number = int(parts[1])
            remove_index = -1
            if 1 <= target_number <= len(products):
                remove_index = target_number - 1
            else:
                for index, product in enumerate(products):
                    if product.get("id") == target_number:
                        remove_index = index
                        break

            if remove_index != -1:
                removed = products.pop(remove_index)
                for index, product in enumerate(products, 1):
                    product["id"] = index
                safe_title = escape_markdown(removed["title"])
                send_telegram(f"🗑 Removed *{safe_title}*.", reply_target)
                return products, True, True

            send_telegram(
                f"❌ Item number {target_number} not found. Check `/list`.",
                reply_target,
            )
        except ValueError:
            send_telegram(
                "❌ Please provide a valid number. Example: `/remove 1`",
                reply_target,
            )
        return products, False, True

    if command in ["/help", "/start"]:
        send_telegram(
            "🤖 *Deal Tracker Commands:*\n\n"
            "• `/add <url> <target>` - Track a product\n"
            "• `/status` - Live check prices + top offers\n"
            "• `/list` - View tracked items\n"
            "• `/remove <num>` - Delete an item\n\n"
            "_Scheduled checks: 08:05, 12:05, 16:05, and 20:05 IST._",
            reply_target,
        )
        return products, False, True

    return products, False, False
