import os
import sqlite3
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timezone

import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

# =========================================================
# ԿԱՐԳԱՎՈՐՈՒՄՆԵՐ
# =========================================================

TOKEN = os.getenv("BOT_TOKEN", "PASTE_BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH = os.getenv("DB_PATH", "shop.db")
SUCCESS_PHOTO = "success.jpg"

# Ցուցադրվում է միայն որպես օրինակ․ իրական փոխանցում մի կատարեք։
DASH_ADDRESS = "XdUiuujqEJQ6UkaPTvkkd53mcmVA7FdzAc"
INSIGHT_API = "https://insight.dash.org/insight-api"
PRICE_API = "https://api.coingecko.com/api/v3/simple/price"
BINANCE_API = "https://api.binance.com/api/v3/ticker/price"

CITIES = [
    "Մալաթիա",
    "Կոմիտաս",
    "Կենտրոն",
    "Զեյթուն",
    "Մասիվ",
    "Աջափնյակ",
    "Էրեբունի",
]

# Գները պահել եմ քո ուղարկած կոդից։
# Եթե երկու թեյերի գները տարբեր են, փոխիր համապատասխան price արժեքները։
PRODUCTS = {
    "tea_05": {
        "name": "Թեյ 0.5 գ ☘️",
        "old_price": 35.00,
        "price": 27.00,
        "description": "Թեյ",
    },
    "tea_01": {
        "name": "Թեյ 0.1 գ ☘️",
        "old_price": 35.00,
        "price": 27.00,
        "description": "Թեյ",
    },
}
