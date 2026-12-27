from pathlib import Path
import zipfile, textwrap, os

base = Path("/mnt/data/dash_shop_demo")
base.mkdir(parents=True, exist_ok=True)

main_py = r'''import os
import sqlite3
import logging
import requests
import telebot

from datetime import datetime, timezone
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

# =========================================================
# DASH SHOP - DEMO VERSION
# Real DASH transfers are NOT accepted or verified here.
# Admin approval below is for testing only.
# =========================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = os.getenv("DB_PATH", "shop.db")

PRICE_API = "https://api.coingecko.com/api/v3/simple/price"
BINANCE_API = "https://api.binance.com/api/v3/ticker/price"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Set it in Render Environment.")

if ADMIN_ID == 0:
    logging.warning("ADMIN_ID is not configured. Admin functions will be unavailable.")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

# In-memory conversation states. If Render restarts, users can start again.
states = {}

CITIES = [
    "Շենգավիթ", "Կենտրոն", "Կվարտալ", "Մալաթիա",
    "Մասիվ", "Զեյթուն", "Աջափնյակ", "Արաբկիր",
    "Էջմիածին", "Աբովյան", "Մասիս"
]


# =========================================================
# DATABASE
# =========================================================

def connect():
    con = sqlite3.connect(DB, timeout=30)
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA foreign_keys=ON")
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
                balance REAL NOT NULL DEFAULT 0
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                city TEXT NOT NULL,
                product TEXT NOT NULL,
                size TEXT NOT NULL,
                price REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS deposits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                order_id INTEGER,
                amount_usd REAL NOT NULL,
                amount_dash REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deposit_id INTEGER UNIQUE,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                created TEXT NOT NULL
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
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (key, value)
            )


def setting(key, default=""):
    with connect() as con:
        row = con.execute(
            "SELECT value FROM settings WHERE key=?",
            (key,)
        ).fetchone()
    return row[0] if row else default


def save_setting(key, value):
    with connect() as con:
        con.execute("""
            INSERT INTO settings(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """, (key, str(value)))


def ensure_customer(user_id):
    with connect() as con:
        con.execute(
            "INSERT OR IGNORE INTO customers(user_id, balance) VALUES (?, 0)",
            (user_id,)
        )


def is_admin(user_id):
    return ADMIN_ID != 0 and user_id == ADMIN_ID


def now_text():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# =========================================================
# DASH PRICE (DISPLAY ONLY)
# =========================================================

def get_dash_price():
    try:
        response = requests.get(
            PRICE_API,
            params={"ids": "dash", "vs_currencies": "usd"},
            timeout=10
        )
        response.raise_for_status()
        price = float(response.json()["dash"]["usd"])
        if price > 0:
            return price
    except Exception:
        logging.exception("CoinGecko price lookup failed")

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
        logging.exception("Binance price lookup failed")

    return None


# =========================================================
# KEYBOARDS
# =========================================================

def main_keyboard(user_id=None):
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton("🍋 Պատվիրել", callback_data="order"),
        InlineKeyboardButton("💰 Իմ բալանսը", callback_data="balance"),
        InlineKeyboardButton("💎 DASH-ի գինը", callback_data="dash_price"),
        InlineKeyboardButton("📋 Իմ պատվերները", callback_data="my_orders")
    )
    if user_id is not None and is_admin(user_id):
        kb.add(InlineKeyboardButton("👨‍💻 Ադմինիստրատորի վահանակ", callback_data="admin_open"))
    return kb


def cities_keyboard():
    kb = InlineKeyboardMarkup(row_width=2)
    for name in CITIES:
        kb.add(InlineKeyboardButton("🟢 " + name, callback_data="city:" + name))
    kb.add(InlineKeyboardButton("↩️ Գլխավոր մենյու", callback_data="home"))
    return kb


def sizes_keyboard():
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("2E", callback_data="size:2E"),
        InlineKeyboardButton("1E", callback_data="size:1E")
    )
    kb.add(InlineKeyboardButton("❌ Չեղարկել", callback_data="home"))
    return kb


def deposit_keyboard(deposit_id):
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton("❌ Չեղարկել հայտը", callback_data=f"cancel_deposit:{deposit_id}"),
        InlineKeyboardButton("🏠 Գլխավոր մենյու", callback_data="home")
    )
    return kb


def confirm_cancel_keyboard(kind, item_id):
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("✅ Այո, չեղարկել", callback_data=f"confirm_{kind}:{item_id}"),
        InlineKeyboardButton("↩️ Ոչ", callback_data=f"back_{kind}:{item_id}")
    )
    return kb


def admin_menu():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton("📸 Ավելացնել / փոխել նկարը", callback_data="admin_photo"),
        InlineKeyboardButton("🗑 Ջնջել նկարը", callback_data="admin_delete_photo"),
        InlineKeyboardButton("📦 Պատվերներ", callback_data="admin_orders"),
        InlineKeyboardButton("💵 Փոխել գները", callback_data="admin_prices"),
        InlineKeyboardButton("💳 Համալրման հայտեր", callback_data="admin_deposits"),
        InlineKeyboardButton("🏠 Գլխավոր մենյու", callback_data="home")
    )
    return kb


# =========================================================
# START / HOME
# =========================================================

@bot.message_handler(commands=["start"])
def start(message):
    ensure_customer(message.from_user.id)
    bot.send_message(
        message.chat.id,
        "☘️ <b>Բարի գալուստ մեր խանութ։</b>\n\n"
        "Խնդրում ենք ընտրել անհրաժեշտ բաժինը։",
        reply_markup=main_keyboard(message.from_user.id)
    )


@bot.callback_query_handler(func=lambda c: c.data == "home")
def home(call):
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "🏠 <b>Գլխավոր մենյու</b>",
        reply_markup=main_keyboard(call.from_user.id)
    )


# =========================================================
# DASH PRICE
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data == "dash_price")
def dash_price(call):
    bot.answer_callback_query(call.id)
    price = get_dash_price()
    if price is None:
        msg = "⚠️ DASH-ի գինը այս պահին հասանելի չէ։ Փորձեք ավելի ուշ։"
    else:
        msg = f"💎 <b>DASH-ի ընթացիկ ցուցադրական փոխարժեքը</b>\n\n💵 1 DASH = ${price:.4f}\n\n<i>Փոխարժեքը ցուցադրական տեղեկատվություն է։</i>"
    bot.send_message(call.message.chat.id, msg)


# =========================================================
# BALANCE
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data == "balance")
def balance(call):
    bot.answer_callback_query(call.id)
    ensure_customer(call.from_user.id)
    with connect() as con:
        row = con.execute(
            "SELECT balance FROM customers WHERE user_id=?",
            (call.from_user.id,)
        ).fetchone()
    amount = float(row[0]) if row else 0.0
    bot.send_message(
        call.message.chat.id,
        f"💰 <b>Ձեր փորձնական բալանսը՝</b> ${amount:.2f}\n\n"
        "ℹ️ Սա միայն բոտի փորձնական հաշվեկշիռն է։"
    )


# =========================================================
# ORDER FLOW
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data == "order")
def order_start(call):
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "🏙 <b>Ընտրեք ձեր քաղաքը կամ տեղանքը։</b>",
        reply_markup=cities_keyboard()
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("city:"))
def choose_city(call):
    bot.answer_callback_query(call.id)
    selected = call.data.split(":", 1)[1]
    if selected not in CITIES:
        bot.send_message(call.message.chat.id, "❌ Անհայտ տեղանք։")
        return

    states[call.from_user.id] = {"city": selected}
    product = setting("product", "Լիմոն")
    photo = setting("photo")

    caption = (
        f"🍋 <b>{product}</b>\n\n"
        f"📍 Տեղանք՝ {selected}\n\n"
        "📦 Խնդրում ենք ընտրել չափը։"
    )

    if photo:
        try:
            bot.send_photo(
                call.message.chat.id,
                photo,
                caption=caption,
                reply_markup=sizes_keyboard()
            )
            return
        except Exception:
            logging.exception("Could not send product photo")

    bot.send_message(
        call.message.chat.id,
        caption,
        reply_markup=sizes_keyboard()
    )


def create_deposit(chat_id, user_id, order_id, amount_usd):
    """
    Creates a DEMO deposit request. It does not create an address
    and does not verify or accept any real cryptocurrency transfer.
    """
    dash_price = get_dash_price()
    if dash_price is None:
        bot.send_message(
            chat_id,
            "⚠️ DASH-ի փոխարժեքը հասանելի չէ, ուստի փորձնական հայտը "
            "չստեղծվեց։ Պատվերը պահպանվել է։ Խնդրում ենք փորձել ավելի ուշ։"
        )
        return None

    amount_dash = round(float(amount_usd) / dash_price, 8)

    with connect() as con:
        cur = con.execute("""
            INSERT INTO deposits
            (user_id, order_id, amount_usd, amount_dash, status, created)
            VALUES (?, ?, ?, ?, 'pending', ?)
        """, (user_id, order_id, amount_usd, amount_dash, now_text()))
        deposit_id = cur.lastrowid

    text = (
        f"🧾 <b>Փորձնական համալրման դիմում #{deposit_id}</b>\n\n"
        f"🍋 Ապրանք՝ {setting('product', 'Լիմոն')}\n"
        f"🧾 Պատվեր՝ #{order_id}\n"
        f"💵 Գումար՝ ${amount_usd:.2f}\n"
        f"💎 Հաշվարկային համարժեք՝ {amount_dash:.8f} DASH\n\n"
        "⚠️ <b>ՓՈՐՁՆԱԿԱՆ ՌԵԺԻՄ</b>\n"
        "Սա իրական վճարման հասցե չէ։ Մի ուղարկեք կրիպտոարժույթ։ "
        "Փոխանցումներ չեն ընդունվում և բլոկչեյնում չեն ստուգվում։\n\n"
        "Հայտը կարող եք չեղարկել ստորև նշված կոճակով։"
    )
    bot.send_message(
        chat_id,
        text,
        reply_markup=deposit_keyboard(deposit_id)
    )
    return deposit_id


@bot.callback_query_handler(func=lambda c: c.data.startswith("size:"))
def choose_size(call):
    bot.answer_callback_query(call.id)
    user_id = call.from_user.id
    state = states.get(user_id)

    if not state or "city" not in state:
        bot.send_message(call.message.chat.id, "Սկսեք նորից՝ /start")
        return

    selected = call.data.split(":", 1)[1]
    if selected not in ("1E", "2E"):
        bot.send_message(call.message.chat.id, "❌ Չափը սխալ է։")
        return

    key = "price_1e" if selected == "1E" else "price_2e"
    try:
        price = float(setting(key))
        if price <= 0:
            raise ValueError
    except (TypeError, ValueError):
        bot.send_message(call.message.chat.id, "⚠️ Ապրանքի գինը սխալ է։ Դիմեք ադմինին։")
        return

    city_name = state["city"]
    product = setting("product", "Լիմոն")

    with connect() as con:
        cur = con.execute("""
            INSERT INTO orders
            (user_id, username, city, product, size, price, status, created)
            VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        """, (
            user_id,
            call.from_user.username or "",
            city_name,
            product,
            selected,
            price,
            now_text()
        ))
        order_id = cur.lastrowid
        con.execute(
            "INSERT OR IGNORE INTO customers(user_id, balance) VALUES (?, 0)",
            (user_id,)
        )

    states.pop(user_id, None)

    bot.send_message(
        call.message.chat.id,
        f"✅ <b>Պատվերը ստեղծվեց՝ #{order_id}</b>\n\n"
        f"🍋 Ապրանք՝ {product}\n"
        f"📍 Տեղանք՝ {city_name}\n"
        f"📦 Չափ՝ {selected}\n"
        f"💵 Գին՝ ${price:.2f}\n\n"
        "Հաջորդիվ կստեղծվի փորձնական համալրման հայտ։"
    )

    create_deposit(call.message.chat.id, user_id, order_id, price)

    if ADMIN_ID:
        try:
            bot.send_message(
                ADMIN_ID,
                f"🆕 <b>Նոր պատվեր #{order_id}</b>\n\n"
                f"👤 Հաճախորդ՝ {user_id}\n"
                f"📍 Տեղանք՝ {city_name}\n"
                f"🍋 Ապրանք՝ {product}\n"
                f"📦 Չափ՝ {selected}\n"
                f"💵 Գին՝ ${price:.2f}"
            )
        except Exception:
            logging.exception("Admin order notification failed")


# =========================================================
# MY ORDERS / CANCEL ORDER
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data == "my_orders")
def my_orders(call):
    bot.answer_callback_query(call.id)
    with connect() as con:
        rows = con.execute("""
            SELECT id, city, product, size, price, status
            FROM orders
            WHERE user_id=?
            ORDER BY id DESC LIMIT 10
        """, (call.from_user.id,)).fetchall()

    if not rows:
        bot.send_message(call.message.chat.id, "📋 Դուք դեռ պատվեր չունեք։")
        return

    for row in rows:
        order_id, city_name, product, size, price, status = row
        kb = InlineKeyboardMarkup()
        if status == "pending":
            kb.add(InlineKeyboardButton(
                "❌ Չեղարկել պատվերը",
                callback_data=f"cancel_order:{order_id}"
            ))
        bot.send_message(
            call.message.chat.id,
            f"🧾 <b>Պատվեր #{order_id}</b>\n\n"
            f"🍋 Ապրանք՝ {product}\n"
            f"📍 Տեղանք՝ {city_name}\n"
            f"📦 Չափ՝ {size}\n"
            f"💵 Գին՝ ${price:.2f}\n"
            f"📌 Կարգավիճակ՝ {status}",
            reply_markup=kb
        )


@bot.callback_query_handler(func=lambda c: c.data.startswith("cancel_order:"))
def cancel_order(call):
    try:
        order_id = int(call.data.split(":", 1)[1])
    except ValueError:
        bot.answer_callback_query(call.id, "Սխալ պատվերի համար։", show_alert=True)
        return

    with connect() as con:
        row = con.execute(
            "SELECT status FROM orders WHERE id=? AND user_id=?",
            (order_id, call.from_user.id)
        ).fetchone()

    if not row or row[0] != "pending":
        bot.answer_callback_query(call.id, "Պատվերը հնարավոր չէ չեղարկել։", show_alert=True)
        return

    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        f"❓ Չեղարկե՞լ պատվեր #{order_id}։",
        reply_markup=confirm_cancel_keyboard("order", order_id)
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("confirm_order:"))
def confirm_cancel_order(call):
    order_id = int(call.data.split(":", 1)[1])
    with connect() as con:
        cur = con.execute("""
            UPDATE orders SET status='cancelled'
            WHERE id=? AND user_id=? AND status='pending'
        """, (order_id, call.from_user.id))
        changed = cur.rowcount

        # Cancel related pending demo deposits too.
        if changed:
            con.execute("""
                UPDATE deposits SET status='cancelled'
                WHERE order_id=? AND user_id=? AND status='pending'
            """, (order_id, call.from_user.id))

    if not changed:
        bot.answer_callback_query(call.id, "Պատվերն արդեն մշակված է։", show_alert=True)
        return

    bot.answer_callback_query(call.id, "Պատվերը չեղարկվեց։")
    bot.send_message(call.message.chat.id, f"❌ Պատվեր #{order_id} չեղարկվեց։")


@bot.callback_query_handler(func=lambda c: c.data.startswith("back_order:"))
def back_order(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "Պատվերը չի չեղարկվել։")


# =========================================================
# CANCEL DEPOSIT
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data.startswith("cancel_deposit:"))
def cancel_deposit(call):
    try:
        deposit_id = int(call.data.split(":", 1)[1])
    except ValueError:
        bot.answer_callback_query(call.id, "Սխալ հայտի համար։", show_alert=True)
        return

    with connect() as con:
        row = con.execute(
            "SELECT status FROM deposits WHERE id=? AND user_id=?",
            (deposit_id, call.from_user.id)
        ).fetchone()

    if not row or row[0] != "pending":
        bot.answer_callback_query(call.id, "Հայտն այլևս ակտիվ չէ։", show_alert=True)
        return

    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "❓ <b>Իսկապե՞ս ցանկանում եք չեղարկել հայտը։</b>",
        reply_markup=confirm_cancel_keyboard("deposit", deposit_id)
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("confirm_deposit:"))
def confirm_cancel_deposit(call):
    deposit_id = int(call.data.split(":", 1)[1])
    with connect() as con:
        cur = con.execute("""
            UPDATE deposits SET status='cancelled'
            WHERE id=? AND user_id=? AND status='pending'
        """, (deposit_id, call.from_user.id))
        changed = cur.rowcount

    if not changed:
        bot.answer_callback_query(call.id, "Հայտը չի գտնվել կամ արդեն մշակվել է։", show_alert=True)
        return

    bot.answer_callback_query(call.id, "Հայտը չեղարկվեց։")
    bot.send_message(call.message.chat.id, f"❌ Համալրման հայտ #{deposit_id} չեղարկվեց։")


@bot.callback_query_handler(func=lambda c: c.data.startswith("back_deposit:"))
def back_deposit(call):
    deposit_id = int(call.data.split(":", 1)[1])
    with connect() as con:
        row = con.execute("""
            SELECT amount_usd, amount_dash, status
            FROM deposits
            WHERE id=? AND user_id=?
        """, (deposit_id, call.from_user.id)).fetchone()

    if not row or row[2] != "pending":
        bot.answer_callback_query(call.id, "Հայտն այլևս ակտիվ չէ։", show_alert=True)
        return

    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        f"💳 <b>Փորձնական հայտ #{deposit_id}</b>\n\n"
        f"💵 Գումար՝ ${row[0]:.2f}\n"
        f"💎 Հաշվարկային համարժեք՝ {row[1]:.8f} DASH\n"
        "⚠️ Իրական փոխանցում չի կատարվում։",
        reply_markup=deposit_keyboard(deposit_id)
    )


# =========================================================
# ADMIN PANEL
# =========================================================

@bot.message_handler(commands=["admin"])
def admin_start(message):
    if not is_admin(message.from_user.id):
        return
    bot.send_message(
        message.chat.id,
        "👨‍💻 <b>Ադմինիստրատորի վահանակ</b>",
        reply_markup=admin_menu()
    )


@bot.callback_query_handler(func=lambda c: c.data == "admin_open")
def admin_open(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Մուտքն արգելված է։", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "👨‍💻 <b>Ադմինիստրատորի վահանակ</b>", reply_markup=admin_menu())


@bot.callback_query_handler(func=lambda c: c.data.startswith("admin_"))
def admin_actions(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Մուտքն արգելված է։", show_alert=True)
        return

    bot.answer_callback_query(call.id)
    action = call.data

    if action == "admin_photo":
        states[call.from_user.id] = {"action": "photo"}
        bot.send_message(call.message.chat.id, "📸 Ուղարկեք ապրանքի նոր նկարը։")

    elif action == "admin_delete_photo":
        save_setting("photo", "")
        bot.send_message(call.message.chat.id, "🗑 Ապրանքի նկարը ջնջվեց։")

    elif action == "admin_orders":
        with connect() as con:
            rows = con.execute("""
                SELECT id, user_id, city, product, size, price, status
                FROM orders ORDER BY id DESC LIMIT 20
            """).fetchall()

        if not rows:
            bot.send_message(call.message.chat.id, "Պատվերներ դեռ չկան։")
            return

        for row in rows:
            bot.send_message(
                call.message.chat.id,
                f"📦 <b>Պատվեր #{row[0]}</b>\n"
                f"👤 {row[1]}\n"
                f"📍 {row[2]}\n"
                f"🍋 {row[3]}\n"
                f"📦 {row[4]}\n"
                f"💵 ${row[5]:.2f}\n"
                f"📌 {row[6]}"
            )

    elif action == "admin_prices":
        states[call.from_user.id] = {"action": "prices"}
        bot.send_message(
            call.message.chat.id,
            "Ուղարկեք մեկ գին այս ձևով՝\n"
            "<code>1E 5.00</code>\n"
            "կամ\n"
            "<code>2E 9.00</code>"
        )

    elif action == "admin_deposits":
        with connect() as con:
            rows = con.execute("""
                SELECT id, user_id, order_id, amount_usd, amount_dash, status
                FROM deposits ORDER BY id DESC LIMIT 20
            """).fetchall()

        if not rows:
            bot.send_message(call.message.chat.id, "Համալրման հայտեր դեռ չկան։")
            return

        for row in rows:
            deposit_id, user_id, order_id, usd, dash, status = row
            kb = InlineKeyboardMarkup()
            if status == "pending":
                kb.add(InlineKeyboardButton(
                    "✅ Փորձնական հաստատել",
                    callback_data=f"demo_paid:{deposit_id}"
                ))
            bot.send_message(
                call.message.chat.id,
                f"💳 <b>Փորձնական հայտ #{deposit_id}</b>\n\n"
                f"👤 Հաճախորդ՝ {user_id}\n"
                f"🧾 Պատվեր՝ #{order_id}\n"
                f"💵 Գումար՝ ${usd:.2f}\n"
                f"💎 DASH համարժեք՝ {dash:.8f}\n"
                f"📌 Կարգավիճակ՝ {status}\n\n"
                "⚠️ Փորձնական հաստատումը իրական վճարում չէ։",
                reply_markup=kb
            )


# =========================================================
# DEMO APPROVAL - ADMIN ONLY, IDEMPOTENT
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data.startswith("demo_paid:"))
def demo_paid(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Միայն ադմինը կարող է հաստատել։", show_alert=True)
        return

    try:
        deposit_id = int(call.data.split(":", 1)[1])
    except ValueError:
        bot.answer_callback_query(call.id, "Սխալ հայտի համար։", show_alert=True)
        return

    credited_user = None
    credited_amount = None

    try:
        with connect() as con:
            con.execute("BEGIN IMMEDIATE")
            deposit = con.execute("""
                SELECT user_id, amount_usd, status
                FROM deposits WHERE id=?
            """, (deposit_id,)).fetchone()

            if not deposit:
                bot.answer_callback_query(call.id, "Հայտը չի գտնվել։", show_alert=True)
                return

            user_id, amount_usd, status = deposit
            if status != "pending":
                bot.answer_callback_query(call.id, "Հայտն արդեն մշակված է։", show_alert=True)
                return

            con.execute(
                "INSERT OR IGNORE INTO customers(user_id, balance) VALUES (?, 0)",
                (user_id,)
            )

            ledger_cur = con.execute("""
                INSERT OR IGNORE INTO ledger(deposit_id, user_id, amount, created)
                VALUES (?, ?, ?, ?)
            """, (deposit_id, user_id, amount_usd, now_text()))

            if ledger_cur.rowcount == 1:
                con.execute(
                    "UPDATE customers SET balance=balance+? WHERE user_id=?",
                    (amount_usd, user_id)
                )

            con.execute(
                "UPDATE deposits SET status='demo_paid' WHERE id=? AND status='pending'",
                (deposit_id,)
            )
            credited_user = user_id
            credited_amount = amount_usd

    except Exception:
        logging.exception("Demo approval failed")
        bot.answer_callback_query(call.id, "Սխալ՝ հաստատումը չկատարվեց։", show_alert=True)
        return

    bot.answer_callback_query(call.id, "Փորձնական հայտը հաստատվեց։")
    try:
        bot.send_message(
            credited_user,
            f"✅ <b>Փորձնական համալրումը հաստատվեց։</b>\n\n"
            f"🧾 Հայտ՝ #{deposit_id}\n"
            f"💵 Ավելացված փորձնական բալանս՝ ${credited_amount:.2f}"
        )
    except Exception:
        logging.exception("Could not notify customer")

    bot.send_message(
        call.message.chat.id,
        f"✅ Փորձնական հայտ #{deposit_id} հաստատվեց։"
    )


# =========================================================
# ADMIN PHOTO UPLOAD
# =========================================================

@bot.message_handler(content_types=["photo"])
def receive_photo(message):
    if not is_admin(message.from_user.id):
        return
    if states.get(message.from_user.id, {}).get("action") != "photo":
        return

    photo_id = message.photo[-1].file_id
    save_setting("photo", photo_id)
    states.pop(message.from_user.id, None)
    bot.reply_to(message, "✅ Նկարը պահպանվեց։")


# =========================================================
# ADMIN PRICE UPDATE
# =========================================================

@bot.message_handler(
    func=lambda m: bool(m.text)
    and states.get(m.from_user.id, {}).get("action") == "prices"
)
def receive_price(message):
    if not is_admin(message.from_user.id):
        return

    parts = message.text.strip().split()
    if len(parts) != 2 or parts[0].upper() not in ("1E", "2E"):
        bot.reply_to(message, "Օրինակ՝ <code>1E 5.00</code>")
        return

    try:
        price = float(parts[1])
        if not (0 < price <= 100000):
            raise ValueError
    except ValueError:
        bot.reply_to(message, "❌ Սխալ գին։ Մուտքագրեք դրական թիվ։")
        return

    key = "price_1e" if parts[0].upper() == "1E" else "price_2e"
    save_setting(key, f"{price:.2f}")
    states.pop(message.from_user.id, None)
    bot.reply_to(message, f"✅ {parts[0].upper()} նոր գինը պահպանվեց՝ ${price:.2f}")


# =========================================================
# ERROR HANDLER / RUN
# =========================================================

@bot.message_handler(commands=["help"])
def help_command(message):
    bot.send_message(
        message.chat.id,
        "Հրամաններ՝\n"
        "/start — գլխավոր մենյու\n"
        "/admin — ադմինի վահանակ (միայն ադմինի համար)"
    )


if __name__ == "__main__":
    init_db()
    logging.info("DASH shop demo bot started")
    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
'''

requirements = """pyTelegramBotAPI==4.29.1
requests>=2.32.0,<3.0
"""

render_yaml = """services:
  - type: worker
    name: dash-shop-bot
    runtime: python
    buildCommand: pip install -r requirements.txt
    startCommand: python main.py
    envVars:
      - key: BOT_TOKEN
        sync: false
      - key: ADMIN_ID
        sync: false
      - key: DB_PATH
        value: /var/data/shop.db
    disk:
      name: dash-shop-data
      mountPath: /var/data
      sizeGB: 1
"""

readme = """# DASH Shop Bot — Demo

## Files
- `main.py` — Telegram bot
- `requirements.txt` — Python dependencies
- `render.yaml` — Render worker + persistent disk configuration

## Render setup
1. Upload these files to a GitHub repository.
2. In Render, create a Blueprint from the repository, or create a Background Worker.
3. Set `BOT_TOKEN` to the Telegram bot token.
4. Set `ADMIN_ID` to the Telegram numeric user ID.
5. Deploy.

## Important
This package is a DEMO only:
- It does not generate DASH payment addresses.
- It does not accept or verify real cryptocurrency transfers.
- The admin approval button only adds demo credit to the local test balance.
- Do not send cryptocurrency to any address based on this bot.

## Admin
Send `/admin` to open the admin panel.
"""

(base / "main.py").write_text(main_py, encoding="utf-8")
(base / "requirements.txt").write_text(requirements, encoding="utf-8")
(base / "render.yaml").write_text(render_yaml, encoding="utf-8")
(base / "README.md").write_text(readme, encoding="utf-8")

zip_path = Path("/mnt/data/dash_shop_demo.zip")
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for p in base.iterdir():
        z.write(p, arcname=f"dash_shop_demo/{p.name}")

print("Created:", zip_path)
print("Included:", ", ".join(p.name for p in base.iterdir()))
