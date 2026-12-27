
import os
import sqlite3
import logging
import threading
import requests
import telebot

from datetime import datetime
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

# ==================================================
# SETTINGS
# ==================================================

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

DB = os.getenv("DB_PATH", "shop.db")

INSIGHT_API = "https://insight.dash.org/insight-api"
PRICE_API = "https://api.coingecko.com/api/v3/simple/price"
BINANCE_API = "https://api.binance.com/api/v3/ticker/price"

if not TOKEN:
    raise ValueError("BOT_TOKEN is missing")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

logging.basicConfig(level=logging.INFO)

# ==================================================
# DATABASE
# ==================================================

def connect():
    con = sqlite3.connect(DB, timeout=30)
    con.execute("PRAGMA busy_timeout=30000")
    return con


def init_db():
    with connect() as con:

        con.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            user_id INTEGER PRIMARY KEY,
            balance REAL DEFAULT 0
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            city TEXT,
            product TEXT,
            size TEXT,
            price REAL,
            status TEXT DEFAULT 'pending',
            created TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            order_id INTEGER,
            amount_usd REAL NOT NULL,
            amount_dash REAL NOT NULL,
            status TEXT DEFAULT 'pending',
            created TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deposit_id INTEGER UNIQUE,
            user_id INTEGER,
            amount REAL,
            created TEXT
        )
        """)

        defaults = {
            "photo": "",
            "price_1e": "5",
            "price_2e": "9",
            "product": "Լիմոն"
        }

        for key, value in defaults.items():
            con.execute(
                "INSERT OR IGNORE INTO settings VALUES (?,?)",
                (key, value)
            )


def setting(key):
    with connect() as con:
        row = con.execute(
            "SELECT value FROM settings WHERE key=?",
            (key,)
        ).fetchone()

    return row[0] if row else ""


def save_setting(key, value):
    with connect() as con:
        con.execute("""
        INSERT INTO settings(key,value)
        VALUES (?,?)
        ON CONFLICT(key)
        DO UPDATE SET value=excluded.value
        """, (key, str(value)))


# ==================================================
# USER STATE
# ==================================================

states = {}


def is_admin(user_id):
    return user_id == ADMIN_ID and ADMIN_ID != 0


# ==================================================
# DASH PRICE
# ==================================================

def get_dash_price():
    try:
        response = requests.get(
            PRICE_API,
            params={
                "ids": "dash",
                "vs_currencies": "usd"
            },
            timeout=10
        )

        response.raise_for_status()

        price = response.json()["dash"]["usd"]

        if price > 0:
            return float(price)

    except Exception:
        logging.exception("CoinGecko price error")

    try:
        response = requests.get(
            BINANCE_API,
            params={"symbol": "DASHUSDT"},
            timeout=10
        )

        response.raise_for_status()

        price = float(response.json()["price"])

        if price > 0:
            return price

    except Exception:
        logging.exception("Binance price error")

    return None


# ==================================================
# KEYBOARDS
# ==================================================

def main_keyboard():
    kb = InlineKeyboardMarkup(row_width=1)

    kb.add(
        InlineKeyboardButton(
            "🍋 Պատվիրել",
            callback_data="order"
        ),
        InlineKeyboardButton(
            "💰 Իմ բալանսը",
            callback_data="balance"
        ),
        InlineKeyboardButton(
            "💎 DASH-ի գինը",
            callback_data="dash_price"
        )
    )

    return kb


def cities():
    kb = InlineKeyboardMarkup(row_width=2)

    names = [
        "Շենգավիթ",
        "Կենտրոն",
        "Կվարտալ",
        "Մալաթիա",
        "Մասիվ",
        "Զեյթուն",
        "Էջմիածին",
        "Աբովյան",
        "Մասիս"
    ]

    for name in names:
        kb.add(
            InlineKeyboardButton(
                "🟢 " + name,
                callback_data="city:" + name
            )
        )

    return kb


def sizes():
    kb = InlineKeyboardMarkup(row_width=2)

    kb.add(
        InlineKeyboardButton(
            "2E",
            callback_data="size:2E"
        ),
        InlineKeyboardButton(
            "1E",
            callback_data="size:1E"
        )
    )

    return kb


def payment_keyboard(deposit_id):
    kb = InlineKeyboardMarkup(row_width=1)

    kb.add(
        InlineKeyboardButton(
            "💰 Փորձնական համալրման հաստատում",
            callback_data=f"demo_paid:{deposit_id}"
        ),
        InlineKeyboardButton(
            "❌ Չեղարկել հայտը",
            callback_data=f"cancel:{deposit_id}"
        )
    )

    return kb


def cancel_keyboard(deposit_id):
    kb = InlineKeyboardMarkup(row_width=2)

    kb.add(
        InlineKeyboardButton(
            "✅ Այո, չեղարկել",
            callback_data=f"confirm_cancel:{deposit_id}"
        ),
        InlineKeyboardButton(
            "↩️ Ոչ, վերադառնալ",
            callback_data=f"back:{deposit_id}"
        )
    )

    return kb


def admin_menu():
    kb = InlineKeyboardMarkup(row_width=1)

    kb.add(
        InlineKeyboardButton(
            "📸 Ավելացնել / փոխել նկարը",
            callback_data="admin_photo"
        ),
        InlineKeyboardButton(
            "🗑 Ջնջել նկարը",
            callback_data="admin_delete"
        ),
        InlineKeyboardButton(
            "📦 Պատվերներ",
            callback_data="admin_orders"
        ),
        InlineKeyboardButton(
            "💵 Փոխել գները",
            callback_data="admin_prices"
        ),
        InlineKeyboardButton(
            "💳 Համալրման հայտեր",
            callback_data="admin_deposits"
        )
    )

    return kb


# ==================================================
# START
# ==================================================

@bot.message_handler(commands=["start"])
def start(message):

    bot.send_message(
        message.chat.id,
        "☘️ <b>Բարի գալուստ մեր խանութ։</b>\n\n"
        "Խնդրում ենք ընտրել անհրաժեշտ բաժինը։",
        reply_markup=main_keyboard()
    )


# ==================================================
# DASH PRICE BUTTON
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data == "dash_price"
)
def dash_price(call):

    bot.answer_callback_query(call.id)

    price = get_dash_price()

    if price is None:
        text = "⚠️ DASH-ի գինը հասանելի չէ։"
    else:
        text = (
            "💎 <b>DASH-ի ընթացիկ փոխարժեքը</b>\n\n"
            f"💵 1 DASH = ${price:.4f}"
        )

    bot.send_message(call.message.chat.id, text)


# ==================================================
# BALANCE
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data == "balance"
)
def balance(call):

    bot.answer_callback_query(call.id)

    with connect() as con:
        con.execute("""
        INSERT OR IGNORE INTO customers(user_id,balance)
        VALUES (?,0)
        """, (call.from_user.id,))

        row = con.execute(
            "SELECT balance FROM customers WHERE user_id=?",
            (call.from_user.id,)
        ).fetchone()

    bot.send_message(
        call.message.chat.id,
        f"💰 <b>Ձեր բալանսը՝</b> ${row[0]:.2f}"
    )


# ==================================================
# ORDER
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data == "order"
)
def order(call):

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        "🏙 <b>Ընտրեք ձեր քաղաքը կամ տեղանքը։</b>",
        reply_markup=cities()
    )


@bot.callback_query_handler(
    func=lambda c: c.data.startswith("city:")
)
def city(call):

    bot.answer_callback_query(call.id)

    selected = call.data.split(":", 1)[1]

    states[call.from_user.id] = {
        "city": selected
    }

    photo = setting("photo")

    text = (
        "🍋 <b>Լիմոն</b>\n\n"
        f"📍 Տեղանք՝ {selected}\n\n"
        "📦 Խնդրում ենք ընտրել չափը։"
    )

    if photo:
        bot.send_photo(
            call.message.chat.id,
            photo,
            caption=text,
            reply_markup=sizes()
        )
    else:
        bot.send_message(
            call.message.chat.id,
            text,
            reply_markup=sizes()
        )


# ==================================================
# CREATE ORDER
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("size:")
)
def size(call):

    bot.answer_callback_query(call.id)

    user_id = call.from_user.id

    if user_id not in states:
        bot.send_message(
            call.message.chat.id,
            "Խնդրում ենք նորից սկսել՝ /start"
        )
        return

    selected = call.data.split(":", 1)[1]

    if selected not in ("1E", "2E"):
        return

    price = float(
        setting(
            "price_2e" if selected == "2E"
            else "price_1e"
        )
    )

    city_name = states[user_id]["city"]

    with connect() as con:
        cur = con.execute("""
        INSERT INTO orders
        (user_id,username,city,product,size,price,created)
        VALUES (?,?,?,?,?,?,?)
        """, (
            user_id,
            call.from_user.username or "",
            city_name,
            setting("product"),
            selected,
            price,
            datetime.now().isoformat()
        ))

        order_id = cur.lastrowid

        con.execute("""
        INSERT OR IGNORE INTO customers(user_id,balance)
        VALUES (?,0)
        """, (user_id,))

    states.pop(user_id, None)

    create_deposit(
        call.message.chat.id,
        user_id,
        order_id,
        price
    )

    try:
        bot.send_message(
            ADMIN_ID,
            f"🆕 <b>Նոր պատվեր #{order_id}</b>\n\n"
            f"👤 Հաճախորդ՝ {user_id}\n"
            f"📍 Տեղանք՝ {city_name}\n"
            f"📦 Չափ՝ {selected}\n"
            f"💵 Գին՝ ${price:.2f}"
        )
    except Exception:
        logging.exception("Admin notification error")


# ==================================================
# CREATE DEMO DEPOSIT
# ==================================================

def create_deposit(chat_id, user_id, order_id, amount_usd):

    price = get_dash_price()

    if price is None:
        bot.send_message(
            chat_id,
            "⚠️ DASH-ի գինը հասանելի չէ։ "
            "Խնդրում ենք փորձել ավելի ուշ։"
        )
        return

    amount_dash = amount_usd / price

    with connect() as con:
        cur = con.execute("""
        INSERT INTO deposits
        (user_id,order_id,amount_usd,amount_dash,status,created)
        VALUES (?,?,?,?,?,?)
        """, (
            user_id,
            order_id,
            amount_usd,
            amount_dash,
            "pending",
            datetime.now().isoformat()
        ))

        deposit_id = cur.lastrowid

    text = (
        f"🧾 <b>ՊԱՏՎԵՐ #{order_id}</b>\n\n"
        f"🍋 Ապրանք՝ {setting('product')}\n"
        f"📦 Գումար՝ ${amount_usd:.2f}\n\n"
        f"💳 <b>ԴԻՄՈՒՄ ՀԱՄԱԼՐՄԱՆ ՀԱՄԱՐ "
        f"#{deposit_id}</b>\n\n"
        "💎 Համալրման եղանակը՝ <b>DASH (DEMO)</b>\n"
        f"💵 Պատվերի արժեքը՝ ${amount_usd:.2f}\n"
        f"💎 Հաշվարկային գումարը՝ {amount_dash:.6f} DASH\n\n"
        "⏳ Սպասում է փորձնական հաստատման։\n\n"
        "ℹ️ <b>Տեղեկատվություն</b>\n\n"
        "⚠️ Սա փորձնական վճարում է։\n"
        "Իրական փոխանցում չի կատարվում։\n"
        "Բալանսը կփոխվի միայն փորձնական հաստատման դեպքում։\n\n"
        "❓ Ցանկանո՞ւմ եք շարունակել։"
    )

    bot.send_message(
        chat_id,
        text,
        reply_markup=payment_keyboard(deposit_id)
    )


# ==================================================
# DEMO PAYMENT CONFIRMATION
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("demo_paid:")
)
def demo_paid(call):

    deposit_id = int(call.data.split(":")[1])

    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(
            call.id,
            "Փորձնական հաստատումը հասանելի է միայն ադմինին։",
            show_alert=True
        )
        return

    with connect() as con:

        con.execute("BEGIN IMMEDIATE")

        deposit = con.execute("""
        SELECT user_id,amount_usd,status
        FROM deposits WHERE id=?
        """, (deposit_id,)).fetchone()

        if not deposit:
            bot.answer_callback_query(call.id, "Հայտը չի գտնվել։")
            return

        if deposit[2] != "pending":
            bot.answer_callback_query(
                call.id,
                "Հայտն արդեն մշակված է։",
                show_alert=True
            )
            return

        con.execute("""
        UPDATE deposits
        SET status='demo_paid'
        WHERE id=? AND status='pending'
        """, (deposit_id,))

        con.execute("""
        INSERT OR IGNORE INTO customers(user_id,balance)
        VALUES (?,0)
        """, (deposit[0],))

        con.execute("""
        INSERT OR IGNORE INTO ledger
        (deposit_id,user_id,amount,created)
        VALUES (?,?,?,?)
        """, (
            deposit_id,
            deposit[0],
            deposit[1],
            datetime.now().isoformat()
        ))

        con.execute("""
        UPDATE customers
        SET balance=balance+?
        WHERE user_id=?
          AND EXISTS (
            SELECT 1 FROM ledger
            WHERE deposit_id=?
          )
          AND changes()=1
        """, (
            deposit[1],
            deposit[0],
            deposit_id
        ))

    bot.answer_callback_query(call.id, "Հաստատվեց։")

    bot.send_message(
        deposit[0],
        f"✅ <b>Փորձնական համալրումը հաստատվեց։</b>\n\n"
        f"🧾 Հայտ՝ #{deposit_id}\n"
        f"💵 Գումար՝ ${deposit[1]:.2f}"
    )

    bot.send_message(
        call.message.chat.id,
        f"✅ Փորձնական հայտ #{deposit_id} հաստատվեց։"
    )


# ==================================================
# CANCEL DEPOSIT
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("cancel:")
)
def cancel_deposit(call):

    deposit_id = int(call.data.split(":")[1])

    with connect() as con:
        row = con.execute(
            "SELECT user_id,status FROM deposits WHERE id=?",
            (deposit_id,)
        ).fetchone()

    if not row or row[0] != call.from_user.id:
        bot.answer_callback_query(
            call.id,
            "Հասանելի չէ։",
            show_alert=True
        )
        return

    if row[1] != "pending":
        bot.answer_callback_query(
            call.id,
            "Այս հայտը այլևս ակտիվ չէ։",
            show_alert=True
        )
        return

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        "❓ <b>Իսկապե՞ս ցանկանում եք չեղարկել ձեր հարցումը։</b>",
        reply_markup=cancel_keyboard(deposit_id)
    )


@bot.callback_query_handler(
    func=lambda c: c.data.startswith("confirm_cancel:")
)
def confirm_cancel(call):

    deposit_id = int(call.data.split(":")[1])

    with connect() as con:
        cur = con.execute("""
        UPDATE deposits
        SET status='cancelled'
        WHERE id=? AND user_id=? AND status='pending'
        """, (
            deposit_id,
            call.from_user.id
        ))

        changed = cur.rowcount

    if not changed:
        bot.answer_callback_query(
            call.id,
            "Հայտը չի գտնվել կամ արդեն մշակվել է։",
            show_alert=True
        )
        return

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        f"❌ Համալրման հայտ #{deposit_id} չեղարկվեց։"
    )


@bot.callback_query_handler(
    func=lambda c: c.data.startswith("back:")
)
def back_deposit(call):

    deposit_id = int(call.data.split(":")[1])

    with connect() as con:
        row = con.execute("""
        SELECT user_id,status,amount_usd,amount_dash
        FROM deposits WHERE id=?
        """, (deposit_id,)).fetchone()

    if not row or row[0] != call.from_user.id or row[1] != "pending":
        bot.answer_callback_query(
            call.id,
            "Հայտն այլևս ակտիվ չէ։"
        )
        return

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        f"💳 <b>Համալրման հայտ #{deposit_id}</b>\n\n"
        f"💵 Գումար՝ ${row[2]:.2f}\n"
        f"💎 DASH՝ {row[3]:.6f}\n\n"
        "⏳ Սպասում է փորձնական հաստատման։",
        reply_markup=payment_keyboard(deposit_id)
    )


# ==================================================
# ADMIN PANEL
# ==================================================

@bot.message_handler(commands=["admin"])
def admin_start(message):

    if not is_admin(message.from_user.id):
        return

    bot.send_message(
        message.chat.id,
        "👨‍💻 <b>Ադմինիստրատորի վահանակ</b>",
        reply_markup=admin_menu()
    )


@bot.callback_query_handler(
    func=lambda c: c.data.startswith("admin_")
)
def admin_actions(call):

    if not is_admin(call.from_user.id):
        bot.answer_callback_query(
            call.id,
            "Մուտքն արգելված է։",
            show_alert=True
        )
        return

    bot.answer_callback_query(call.id)

    if call.data == "admin_photo":

        states[call.from_user.id] = {
            "action": "photo"
        }

        bot.send_message(
            call.message.chat.id,
            "📸 Ուղարկեք լիմոնի նոր նկարը։"
        )

    elif call.data == "admin_delete":

        save_setting("photo", "")

        bot.send_message(
            call.message.chat.id,
            "🗑 Նկարը ջնջվեց։"
        )

    elif call.data == "admin_orders":

        with connect() as con:
            rows = con.execute("""
            SELECT id,user_id,city,size,price,status
            FROM orders ORDER BY id DESC LIMIT 15
            """).fetchall()

        if not rows:
            bot.send_message(
                call.message.chat.id,
                "Պատվերներ դեռ չկան։"
            )
            return

        text = "📦 <b>Վերջին պատվերները</b>\n\n"

        for row in rows:
            text += (
                f"🧾 #{row[0]} | {row[5]}\n"
                f"👤 {row[1]}\n"
                f"📍 {row[2]}\n"
                f"📦 {row[3]}\n"
                f"💵 ${row[4]:.2f}\n\n"
            )

        bot.send_message(
            call.message.chat.id,
            text
        )

    elif call.data == "admin_prices":

        states[call.from_user.id] = {
            "action": "prices"
        }

        bot.send_message(
            call.message.chat.id,
            "Ուղարկեք նոր գինը՝\n\n"
            "<code>1E 5.00</code>\n"
            "<code>2E 9.00</code>"
        )

    elif call.data == "admin_deposits":

        with connect() as con:
            rows = con.execute("""
            SELECT id,user_id,amount_usd,status
            FROM deposits ORDER BY id DESC LIMIT 15
            """).fetchall()

        if not rows:
            bot.send_message(
                call.message.chat.id,
                "Համալրման հայտեր դեռ չկան։"
            )
            return

        for row in rows:

            text = (
                f"💳 <b>Հայտ #{row[0]}</b>\n\n"
                f"👤 Հաճախորդ՝ {row[1]}\n"
                f"💵 Գումար՝ ${row[2]:.2f}\n"
                f"📌 Կարգավիճակ՝ {row[3]}"
            )

            kb = InlineKeyboardMarkup()

            if row[3] == "pending":
                kb.add(
                    InlineKeyboardButton(
                        "✅ Փորձնական հաստատել",
                        callback_data=f"demo_paid:{row[0]}"
                    )
                )

            bot.send_message(
                call.message.chat.id,
                text,
                reply_markup=kb
            )


# ==================================================
# PHOTO UPLOAD
# ==================================================

@bot.message_handler(content_types=["photo"])
def receive_photo(message):

    if not is_admin(message.from_user.id):
        return

    state = states.get(message.from_user.id, {})

    if state.get("action") != "photo":
        return

    photo_id = message.photo[-1].file_id

    save_setting("photo", photo_id)

    states.pop(message.from_user.id, None)

    bot.reply_to(
        message,
        "✅ Նկարը պահպանվեց։"
    )


# ==================================================
# PRICE UPDATE
# ==================================================

@bot.message_handler(
    func=lambda m: states.get(
        m.from_user.id, {}
    ).get("action") == "prices"
)
def receive_price(message):

    if not is_admin(message.from_user.id):
        return

    if not message.text:
        return

    parts = message.text.split()

    if len(parts) != 2 or parts[0].upper() not in ("1E", "2E"):
        bot.reply_to(
            message,
            "Օրինակ՝ 1E 5.00"
        )
        return

    try:
        price = float(parts[1])

        if price <= 0 or price > 100000:
            raise ValueError

    except ValueError:
        bot.reply_to(
            message,
            "❌ Սխալ գին։"
        )
        return

    key = (
        "price_1e"
        if parts[0].upper() == "1E"
        else "price_2e"
    )

    save_setting(key, price)

    states.pop(message.from_user.id, None)

    bot.reply_to(
        message,
        f"✅ Նոր գինը պահպանվեց՝ ${price:.2f}"
    )


# ==================================================
# RUN
# ==================================================

if __name__ == "__main__":

    init_db()

    logging.info("Lemon shop bot started")

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
