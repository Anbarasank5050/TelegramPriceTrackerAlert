# Price Tracker

A Python price-monitoring bot for Amazon India and Flipkart. It checks tracked products with Playwright, stores the watchlist in `products.json`, and sends alerts through a Telegram bot. GitHub Actions runs the existing scheduled and manually triggered workflow; a Cloudflare Worker can send Telegram commands to that workflow through `repository_dispatch`.

## How it works

1. `.github/workflows/tracker.yml` starts `tracker.py` on its configured schedule, on manual dispatch, or for the `telegram_trigger` repository-dispatch event.
2. The script reads `products.json`, starts headless Chromium, and either processes a command from the GitHub event payload or checks the watchlist.
3. Changed watchlist state is saved to `products.json`; the workflow commits the file when it changes.
4. Telegram messages are sent using the configured bot token and default chat ID.

The scheduled checks run at 08:05, 12:05, 16:05, and 20:05 IST. Manual and Telegram-triggered runs remain available. The Cloudflare Worker is an external command bridge and is not included in this repository.

## Telegram commands

| Command | Description |
| --- | --- |
| `/add <url> <target_price>` | Add a product to the watchlist |
| `/list` | Show tracked products and their last saved prices |
| `/status` | Scrape and report current prices and stock |
| `/update` or `/check` | Alias for `/status` |
| `/remove <number>` | Remove a product by its list number |
| `/help` or `/start` | Show available commands |

For the Worker-to-GitHub handoff, `tracker.py` reads the `client_payload` object from `GITHUB_EVENT_PATH`, using its `chat_id` and `text` fields.

## Configuration and local run

Configure these values as GitHub Actions repository secrets:

- `TELEGRAM_BOT_TOKEN`: Telegram bot token.
- `TELEGRAM_CHAT_ID`: default destination for scheduled alerts.

For local development, put the same two values in a root-level `.env` file:

```dotenv
TELEGRAM_BOT_TOKEN=your-bot-token
TELEGRAM_CHAT_ID=your-chat-id
```

The application loads simple `KEY=VALUE` entries from `.env` using Python's standard library; no dotenv package is needed. The `.env` file is ignored by Git; never commit it or paste its contents into logs or chat. Values already set in the process environment take precedence. GitHub Actions continues to use its repository secrets and does not need a `.env` file.

GitHub Actions caches pip downloads and the Playwright browser between runs. The first run still downloads them; on later runs the browser download is skipped when the version-matched cache is restored. The workflow checks Chromium's shared-library dependencies and installs them only if missing.

Product scraping waits for page elements instead of sleeping for a fixed delay. Amazon short links are saved as canonical product links after a successful resolution, avoiding repeat redirect requests on later checks.

The Worker also needs the GitHub permissions and credentials required to dispatch the `telegram_trigger` event. Keep those credentials in the Worker's secret store; do not commit them to this repository.

To run the existing tracker locally:

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
$env:TELEGRAM_BOT_TOKEN = "your-bot-token"
$env:TELEGRAM_CHAT_ID = "your-chat-id"
python tracker.py
```

Without a GitHub event payload, a local run performs a routine watchlist check. This launches a real browser and makes requests to the retail sites and Telegram.

## Automated tests

The tests use Python's built-in `unittest` framework and mock scraping and Telegram calls. They do not launch a browser, contact retail sites, or send Telegram messages.

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Tests currently cover helper parsing/formatting, store routing, JSON persistence, and stock-only change handling in manual and routine checks.

## Project layout

```text
.
├── .github/workflows/tracker.yml  # Existing scheduled/manual/dispatch execution
├── price_tracker/
│   ├── __init__.py                # Application package
│   ├── app.py                     # Browser lifecycle and application flow
│   ├── commands.py                # Telegram watchlist commands
│   ├── common.py                  # Parsing, URL, offer, and message helpers
│   ├── monitor.py                 # Scheduled price and stock alerts
│   ├── scrapers.py                # Amazon and Flipkart browser scraping
│   ├── settings.py                # Environment-backed configuration
│   ├── storage.py                 # JSON watchlist persistence
│   └── telegram.py                # Telegram API and event payload handling
├── products.json                  # Persistent watchlist
├── requirements.txt               # Runtime dependencies (Playwright and requests)
├── tests/
│   ├── test_commands.py           # Offline command-handler tests
│   ├── test_helpers.py            # Offline parsing and formatting tests
│   ├── test_monitor.py            # Offline routine-check tests
│   ├── test_scrapers.py           # Store-routing tests with scrapers mocked
│   └── test_storage.py            # Isolated JSON persistence tests
└── tracker.py                     # Stable entry point for GitHub Actions
```

Each application module has a short docstring describing its responsibility. Keep new behavior in the matching module and add offline tests under `tests/`; `tracker.py` stays small so the existing workflow command does not need to change.

## Notes and limitations

- Retail pages change frequently, so scraper selectors and price fallbacks may need maintenance.
- A price of `0` means the scraper could not identify a price; it should not be interpreted as a free product.
- The watchlist is a JSON file committed to the repository, not a separate database.
- RAG/AI is not part of the current runtime. The deterministic price and stock checks are the source of truth for alerts.
