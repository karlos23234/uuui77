
import os
import sqlite3
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

# =========================
# CONFIGURATION
# =========================

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH = os.getenv("DB_PATH", "shop.db")

if not TOKEN:
    raise ValueError("BOT_TOKEN-ը սահմանված չէ")

bot = telebot.TeleBot(TOKEN)
logging.basicConfig(level=logging.INFO)

# =========================
# PRODUCTS
# =========================

PRODUCTS = {
    "tea100": {
        "name": "Սև թեյ 100 գ ☕",
        "price": 5.00
    },
    "tea250": {
        "name": "Կանաչ թեյ 250 գ 🍵",
        "price": 12.00
    },
    "tea500": {
        "name": "Բուսական թեյ 500 գ 🌿",
        "price": 18.00
    }
}

CITIES = {
    "ԵՐԵՎԱՆ": [
        "Շենգավիթ",
        "Կենտրոն",
        "Քվարտալ",
        "Մալաթիա",
        "Մասիվ",
        "Զեյթուն"
    ],
    "ՄԱՐԶԵՐ": [
        "Էջմիածին",
        "Աբովյան",
        "Մասիս"
    ]
}

user_data = {}

# =========================
# DATABASE
# =========================

def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                product TEXT,
                price REAL,
                city TEXT,
                status TEXT DEFAULT 'Նոր պատվեր',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

init_db()

# =========================
# START
# =========================

@bot.message_handler(commands=["start"])
def start(message):
    user_id = message.from_user.id
    user_data.pop(user_id, None)

    keyboard = InlineKeyboardMarkup()
    keyboard.add(
        InlineKeyboardButton(
            "🛍 Ընտրել ապրանքը",
            callback_data="products"
        )
    )

    bot.send_message(
        user_id,
        "Բարի գալուստ ☘️\n\n"
        "Ընտրեք անհրաժեշտ բաժինը։",
        reply_markup=keyboard
    )

# =========================
# PRODUCTS MENU
# =========================

@bot.callback_query_handler(func=lambda c: c.data == "products")
def products_menu(call):
    keyboard = InlineKeyboardMarkup(row_width=1)

    for key, product in PRODUCTS.items():
        keyboard.add(
            InlineKeyboardButton(
                f"{product['name']} — ${product['price']:.2f}",
                callback_data=f"product_{key}"
            )
        )

    bot.edit_message_text(
        "🛍 Ընտրեք ապրանքը։",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=keyboard
    )

    bot.answer_callback_query(call.id)

# =========================
# PRODUCT SELECTION
# =========================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("product_")
)
def select_product(call):
    key = call.data.replace("product_", "")

    if key not in PRODUCTS:
        bot.answer_callback_query(
            call.id,
            "Ապրանքը գտնված չէ։"
        )
        return

    user_data[call.from_user.id] = {
        "product": key
    }

    keyboard = InlineKeyboardMarkup(row_width=2)

    for group, cities in CITIES.items():
        keyboard.add(
            InlineKeyboardButton(
                f"📍 {group}",
                callback_data="ignore"
            )
        )

        for city in cities:
            keyboard.add(
                InlineKeyboardButton(
                    f"🟢 {city}",
                    callback_data=f"city_{city}"
                )
            )

    bot.edit_message_text(
        "🏙 Ընտրեք ձեր քաղաքը։",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=keyboard
    )

    bot.answer_callback_query(call.id)

# =========================
# UNUSED BUTTON
# =========================

@bot.callback_query_handler(func=lambda c: c.data == "ignore")
def ignore_button(call):
    bot.answer_callback_query(call.id)

# =========================
# CITY SELECTION
# =========================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("city_")
)
def select_city(call):
    user_id = call.from_user.id

    if user_id not in user_data:
        bot.answer_callback_query(
            call.id,
            "Սկսեք նորից /start հրամանով։"
        )
        return

    city = call.data.replace("city_", "")

    allowed_cities = [
        city_name
        for cities in CITIES.values()
        for city_name in cities
    ]

    if city not in allowed_cities:
        bot.answer_callback_query(
            call.id,
            "Քաղաքը գտնված չէ։"
        )
        return

    data = user_data[user_id]
    key = data["product"]
    product = PRODUCTS[key]

    username = call.from_user.username or "Չկա"

    # SAVE ORDER

    with sqlite3.connect(DB_PATH) as db:
        cursor = db.execute("""
            INSERT INTO orders
            (user_id, username, product, price, city)
            VALUES (?, ?, ?, ?, ?)
        """, (
            user_id,
            username,
            product["name"],
            product["price"],
            city
        ))

        order_id = cursor.lastrowid

    # CUSTOMER MESSAGE

    bot.send_message(
        user_id,
        f"🧾 Պատվեր #{order_id}\n\n"
        f"🛍 Ապրանք՝ {product['name']}\n"
        f"🏙 Քաղաք՝ {city}\n"
        f"💵 Արժեքը՝ ${product['price']:.2f}\n\n"
        "✅ Պատվերը գրանցված է։\n"
        "Վճարումը և առաքումը կհամաձայնեցվեն օպերատորի հետ։"
    )

    # ADMIN MESSAGE

    if ADMIN_ID:
        try:
            bot.send_message(
                ADMIN_ID,
                f"🛒 ՆՈՐ ՊԱՏՎԵՐ #{order_id}\n\n"
                f"👤 Օգտատեր՝ {user_id}\n"
                f"📱 Username՝ @{username}\n"
                f"🛍 Ապրանք՝ {product['name']}\n"
                f"🏙 Քաղաք՝ {city}\n"
                f"💵 Գին՝ ${product['price']:.2f}\n"
                f"📌 Կարգավիճակ՝ Նոր պատվեր"
            )
        except Exception:
            logging.exception(
                "Ադմինին հաղորդագրություն ուղարկելու սխալ"
            )

    user_data.pop(user_id, None)

    bot.answer_callback_query(
        call.id,
        "Պատվերը գրանցված է։"
    )

# =========================
# ADMIN ORDERS
# =========================

@bot.message_handler(commands=["orders"])
def admin_orders(message):

    if message.from_user.id != ADMIN_ID:
        bot.reply_to(
            message,
            "⛔ Դուք չունեք թույլտվություն։"
        )
        return

    with sqlite3.connect(DB_PATH) as db:
        rows = db.execute("""
            SELECT id, product, price, city, status
            FROM orders
            ORDER BY id DESC
            LIMIT 10
        """).fetchall()

    if not rows:
        bot.reply_to(
            message,
            "Պատվերներ դեռ չկան։"
        )
        return

    result = "📋 ՎԵՐՋԻՆ 10 ՊԱՏՎԵՐՆԵՐԸ\n\n"

    for order in rows:
        result += (
            f"🧾 #{order[0]}\n"
            f"🛍 {order[1]}\n"
            f"💵 ${order[2]:.2f}\n"
            f"🏙 {order[3]}\n"
            f"📌 {order[4]}\n\n"
        )

    bot.send_message(
        message.chat.id,
        result
    )

# =========================
# HEALTH CHECK FOR RENDER
# =========================

class HealthHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")

    def log_message(self, *args):
        pass


def run_server():
    port = int(os.getenv("PORT", "10000"))

    server = HTTPServer(
        ("0.0.0.0", port),
        HealthHandler
    )

    server.serve_forever()

# =========================
# RUN BOT
# =========================

if __name__ == "__main__":

    threading.Thread(
        target=run_server,
        daemon=True
    ).start()

    logging.info("Bot started successfully")

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
