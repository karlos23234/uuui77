# Telegram Toy Shop Bot

## Files
- `bot.py` — Telegram bot
- `requirements.txt` — Python dependency
- `success.jpg` — optional image sent after admin approval (add your own image)

## Run locally
1. Install Python 3.10+
2. `pip install -r requirements.txt`
3. Set environment variables:
   - `BOT_TOKEN` = Telegram bot token
   - `ADMIN_ID` = your numeric Telegram user ID
4. Run: `python bot.py`

## Render
Create a **Background Worker**:
- Build command: `pip install -r requirements.txt`
- Start command: `python bot.py`
- Environment variables: `BOT_TOKEN`, `ADMIN_ID`

This package is a catalog and order-request bot. It does not process cryptocurrency payments or automatically credit balances.
