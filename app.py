
import os
import sqlite3
import logging
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

# ================= CONFIG =================

TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH = os.getenv("DB_PATH", "shop.db")
PORT = int(os.getenv("PORT", "10000"))

PRICE_API = "https://api.coingecko.com/api/v3/simple/price"
BINANCE_API = "https://api.binance.com/api/v3/ticker/price"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN-ը սահմանված չէ")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

PRODUCTS = {
    "tea_05": {"name": "Թեյ 0.5 գ ☘️", "price": 27},
    "tea_01": {"name": "Թեյ 0.1 գ ☘️", "price": 27},
}

CITIES = [
    "Մալաթիա", "Կոմիտաս", "Կենտրոն",
    "Զեյթուն", "Մասիվ", "Աջափնյակ", "Էրեբունի"
]

logging.basicConfig(level=logging.INFO)


# ================= DATABASE =================

def connect():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with connect() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            city TEXT DEFAULT '',
            balance REAL DEFAULT 0
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS topups(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL,
            dash_amount REAL,
            dash_price REAL,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            product TEXT,
            price REAL,
            created_at TEXT
        )
        """)


def register_user(user):
    with connect() as con:
        con.execute("""
        INSERT INTO users(user_id, username)
        VALUES(?,?)
        ON CONFLICT(user_id)
        DO UPDATE SET username=excluded.username
        """, (user.id, user.username or ""))


# ================= DASH PRICE =================

def get_dash_price():
    try:
        r = requests.get(
            PRICE_API,
            params={"ids": "dash", "vs_currencies": "usd"},
            timeout=10
        )
        r.raise_for_status()
        price = float(r.json()["dash"]["usd"])

        if price > 0:
            return price
    except Exception as e:
        logging.warning("CoinGecko error: %s", e)

    try:
        r = requests.get(
            BINANCE_API,
            params={"symbol": "DASHUSDT"},
            timeout=10
        )
        r.raise_for_status()
        price = float(r.json()["price"])

        if price > 0:
            return price
    except Exception as e:
        logging.warning("Binance error: %s", e)

    return None


def usd_to_dash(amount):
    price = get_dash_price()

    if price is None:
        return None, None

    return round(amount / price, 8), price


# ================= KEYBOARDS =================

def main_keyboard():
    kb = InlineKeyboardMarkup(row_width=2)

    kb.add(
        InlineKeyboardButton("🛍 Ապրանքներ", callback_data="products"),
        InlineKeyboardButton("💰 Բալանս", callback_data="balance")
    )

    kb.add(
        InlineKeyboardButton("➕ Համալրել", callback_data="topup"),
        InlineKeyboardButton("🏙 Քաղաք", callback_data="city")
    )

    kb.add(
        InlineKeyboardButton("📞 Օպերատոր", callback_data="operator")
    )

    return kb


def products_keyboard():
    kb = InlineKeyboardMarkup(row_width=1)

    for key, p in PRODUCTS.items():
        kb.add(
            InlineKeyboardButton(
                f"{p['name']} — ${p['price']}",
                callback_data=f"buy:{key}"
            )
        )

    kb.add(
        InlineKeyboardButton("⬅️ Հետ", callback_data="home")
    )

    return kb


def topup_keyboard():
    kb = InlineKeyboardMarkup(row_width=3)

    for amount in [5, 10, 18, 25, 50]:
        kb.add(
            InlineKeyboardButton(
                f"${amount}",
                callback_data=f"topup:{amount}"
            )
        )

    kb.add(
        InlineKeyboardButton("⬅️ Հետ", callback_data="home")
    )

    return kb


# ================= START =================

@bot.message_handler(commands=["start"])
def start(message):
    register_user(message.from_user)

    bot.send_message(
        message.chat.id,
        "Բարի գալուստ ☘️\n\nԸնտրեք անհրաժեշտ բաժինը։",
        reply_markup=main_keyboard()
    )


# ================= CALLBACKS =================

@bot.callback_query_handler(func=lambda c: True)
def callbacks(call):
    register_user(call.from_user)

    data = call.data
    uid = call.from_user.id
    chat = call.message.chat.id

    bot.answer_callback_query(call.id)

    if data == "home":
        bot.send_message(
            chat,
            "Գլխավոր մենյու",
            reply_markup=main_keyboard()
        )
        return

    if data == "products":
        bot.send_message(
            chat,
            "🛍 Ընտրեք ապրանքը։",
            reply_markup=products_keyboard()
        )
        return

    if data == "balance":
        with connect() as con:
            row = con.execute(
                "SELECT balance FROM users WHERE user_id=?",
                (uid,)
            ).fetchone()

        balance = row["balance"] if row else 0

        bot.send_message(
            chat,
            f"💰 Ձեր բալանսը՝ ${balance:.2f}",
            reply_markup=main_keyboard()
        )
        return

    if data == "topup":
        bot.send_message(
            chat,
            "💵 Ընտրեք համալրման գումարը։",
            reply_markup=topup_keyboard()
        )
        return

    if data.startswith("topup:"):
        amount = float(data.split(":")[1])

        dash, price = usd_to_dash(amount)

        if dash is None:
            bot.send_message(
                chat,
                "⚠️ Փոխարժեքը հասանելի չէ։ Փորձեք ավելի ուշ։"
            )
            return

        with connect() as con:
            cur = con.execute("""
                INSERT INTO topups(
                    user_id, amount, dash_amount,
                    dash_price, created_at
                )
                VALUES(?,?,?,?,?)
            """, (
                uid,
                amount,
                dash,
                price,
                datetime.now(timezone.utc).isoformat()
            ))

            request_id = cur.lastrowid

        bot.send_message(
            chat,
            f"📩 <b>Համալրման դիմում #{request_id}</b>\n\n"
            f"💳 Եղանակ՝ DASH\n"
            f"💰 Բալանսի համալրում՝ ${amount:.2f}\n"
            f"💱 Փոխարժեք՝ ${price:.2f}\n"
            f"💵 Հաշվարկված համարժեք՝ {dash:.8f} DASH\n\n"
            "⏳ Ձեր դիմումը գրանցվել է։\n"
            "Վճարման մանրամասների համար կապվեք օպերատորի հետ։\n"
            "Գումարը բալանսին կավելացվի ադմինի հաստատումից հետո։"
        )

        if ADMIN_ID:
            bot.send_message(
                ADMIN_ID,
                f"🆕 Նոր դիմում #{request_id}\n"
                f"Օգտատեր՝ {uid}\n"
                f"Գումար՝ ${amount:.2f}\n"
                f"DASH՝ {dash:.8f}\n"
                f"Հաստատելու հրամանը՝ "
                f"/approve_topup_{request_id}"
            )

        return

    if data.startswith("buy:"):
        key = data.split(":")[1]
        product = PRODUCTS.get(key)

        if not product:
            return

        with connect() as con:
            cur = con.execute("""
                INSERT INTO orders(user_id, product, price, created_at)
                VALUES(?,?,?,?)
            """, (
                uid,
                product["name"],
                product["price"],
                datetime.now(timezone.utc).isoformat()
            ))

            order_id = cur.lastrowid

        bot.send_message(
            chat,
            f"🧾 Պատվեր #{order_id}\n\n"
            f"🛍 {product['name']}\n"
            f"💵 Գին՝ ${product['price']:.2f}\n\n"
            "Պատվերը գրանցված է։"
        )

        if ADMIN_ID:
            bot.send_message(
                ADMIN_ID,
                f"🛒 Նոր պատվեր #{order_id}\n"
                f"Օգտատեր՝ {uid}\n"
                f"Ապրանք՝ {product['name']}"
            )

        return

    if data == "city":
        kb = InlineKeyboardMarkup(row_width=2)

        for city in CITIES:
            kb.add(
                InlineKeyboardButton(
                    city,
                    callback_data=f"city:{city}"
                )
            )

        bot.send_message(chat, "🏙 Ընտրեք քաղաքը։", reply_markup=kb)
        return

    if data.startswith("city:"):
        city = data.split(":", 1)[1]

        if city not in CITIES:
            return

        with connect() as con:
            con.execute(
                "UPDATE users SET city=? WHERE user_id=?",
                (city, uid)
            )

        bot.send_message(chat, f"✅ Քաղաքը պահպանվեց՝ {city}")
        return

    if data == "operator":
        bot.send_message(
            chat,
            "📞 Օպերատոր՝ @YOUR_OPERATOR_USERNAME"
        )


# ================= ADMIN =================

@bot.message_handler(regexp=r"^/approve_topup_\d+$")
def approve_topup(message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        bot.reply_to(message, "Թույլտվություն չկա։")
        return

    request_id = int(message.text.rsplit("_", 1)[1])

    with connect() as con:
        row = con.execute(
            "SELECT * FROM topups WHERE id=?",
            (request_id,)
        ).fetchone()

        if not row:
            bot.reply_to(message, "Դիմումը չի գտնվել։")
            return

        if row["status"] != "pending":
            bot.reply_to(message, "Դիմումն արդեն մշակված է։")
            return

        con.execute(
            "UPDATE users SET balance=balance+? WHERE user_id=?",
            (row["amount"], row["user_id"])
        )

        con.execute(
            "UPDATE topups SET status='approved' WHERE id=?",
            (request_id,)
        )

    bot.reply_to(message, "✅ Համալրումը հաստատվեց։")

    bot.send_message(
        row["user_id"],
        f"✅ Համալրման դիմում #{request_id} հաստատվել է։\n"
        f"💰 Բալանսին ավելացվել է ${row['amount']:.2f}։"
    )


@bot.message_handler(commands=["pending"])
def pending(message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return

    with connect() as con:
        rows = con.execute("""
            SELECT id, user_id, amount
            FROM topups
            WHERE status='pending'
            ORDER BY id DESC
            LIMIT 20
        """).fetchall()

    if not rows:
        bot.reply_to(message, "Սպասող դիմումներ չկան։")
        return

    text = "📋 Սպասող դիմումներ\n\n"

    for row in rows:
        text += (
            f"#{row['id']} | "
            f"User: {row['user_id']} | "
            f"${row['amount']:.2f}\n"
        )

    bot.reply_to(message, text)


# ================= RENDER SERVER =================

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")

    def log_message(self, *args):
        pass


def run_server():
    server = HTTPServer(("0.0.0.0", PORT), HealthHandler)
    server.serve_forever()


# ================= RUN =================

if __name__ == "__main__":
    init_db()

    threading.Thread(
        target=run_server,
        daemon=True
    ).start()

    logging.info("Telegram bot started")

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
