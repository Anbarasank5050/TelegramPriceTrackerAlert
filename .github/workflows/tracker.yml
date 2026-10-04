name: Price Checker Bot

on:
  schedule:
    # Runs automatically every 4 hours
    - cron: '0 */4 * * *'
  # Allows the Telegram webhook to trigger this workflow instantly
  repository_dispatch:
    types: [telegram_trigger]
  # Allows manual runs from GitHub UI
  workflow_dispatch:

permissions:
  contents: write

jobs:
  check-deals:
    runs-on: ubuntu-latest
    steps:
      - name: Check out repo
        uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt
          playwright install --with-deps chromium

      - name: Run tracker script
        env:
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
        run: python tracker.py

      - name: Commit & Push updated products.json
        run: |
          git config --global user.name "PriceTrackerBot"
          git config --global user.email "bot@github-actions.internal"
          git add products.json
          git diff --quiet && git diff --staged --quiet || (git commit -m "Auto-update tracked prices [skip ci]" && git push)
