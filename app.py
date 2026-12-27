from pathlib import Path

code = r'''import os
import sqlite3
import logging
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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")


# =========================================================
# ՏՎՅԱԼՆԵՐԻ ԲԱԶԱ
# =========================================================

def db():
    return sqlite3.connect(DB_PATH, timeout=20)


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                city TEXT,
                balance_usd REAL NOT NULL DEFAULT 0
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_id TEXT NOT NULL,
                city TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_usd REAL NOT NULL,
                amount_dash REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'demo',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Հին shop.db բազաների հետ համատեղելիություն։
        columns = {
            row[1] for row in con.execute("PRAGMA table_info(users)").fetchall()
        }
        if "balance_usd" not in columns:
            con.execute(
                "ALTER TABLE users ADD COLUMN balance_usd REAL NOT NULL DEFAULT 0"
            )


def register_user(user):
    with db() as con:
        con.execute(
            """
            INSERT INTO users(user_id, username)
            VALUES(?, ?)
            ON CONFLICT(user_id) DO UPDATE SET username=excluded.username
            """,
            (user.id, user.username or ""),
        )


def get_user(user_id):
    with db() as con:
        return con.execute(
            "SELECT user_id, username, city, balance_usd FROM users WHERE user_id=?",
            (user_id,),
        ).fetchone()


def get_city(user_id):
    row = get_user(user_id)
    return row[2] if row else None


def get_balance(user_id):
    row = get_user(user_id)
    return float(row[3]) if row else 0.0


# =========================================================
# ՍՏԵՂԾՈՒՄ ԵՆՔ ՍՏԵՂՆԱՇԱՐԵՐԸ
# =========================================================

def country_keyboard():
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("🇦🇲 Հայաստան", callback_data="country:am"))
    return kb


def city_keyboard():
    kb = InlineKeyboardMarkup(row_width=2)
    for city in CITIES:
        kb.add(InlineKeyboardButton(
            f"📍 {city}",
            callback_data=f"city:{city}",
        ))
    return kb


def main_keyboard():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("☘️ Թեյ 0.5 գ", callback_data="product:tea_05"))
    kb.add(InlineKeyboardButton("☘️ Թեյ 0.1 գ", callback_data="product:tea_01"))
    kb.add(InlineKeyboardButton("💰 Իմ հաշվեկշիռը", callback_data="balance"))
    kb.add(InlineKeyboardButton("➕ DASH համալրում (դեմո)", callback_data="topup"))
    kb.add(InlineKeyboardButton("📋 Իմ պատվերները", callback_data="orders"))
    kb.add(InlineKeyboardButton("🏙 Փոխել քաղաքը", callback_data="change_city"))
    return kb


def product_keyboard(product_id):
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton(
        "🛒 Պատվիրել",
        callback_data=f"order:{product_id}",
    ))
    kb.add(InlineKeyboardButton("⬅️ Վերադառնալ", callback_data="home"))
    return kb


def admin_order_keyboard(order_id):
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton(
        "✅ Հաստատել հայտը",
        callback_data=f"approve:{order_id}",
    ))
    kb.add(InlineKeyboardButton(
        "❌ Մերժել հայտը",
        callback_data=f"reject:{order_id}",
    ))
    return kb


# =========================================================
# /START
# =========================================================

@bot.message_handler(commands=["start"])
def start(message):
    register_user(message.from_user)
    bot.send_message(
        message.chat.id,
        "🌍 <b>Բարի գալուստ։</b>\n"
        "🛍 <b>Darth Vader TM</b>\n\n"
        "🇦🇲 Ընտրիր երկիրը։",
        reply_markup=country_keyboard(),
    )


@bot.callback_query_handler(func=lambda c: c.data == "country:am")
def choose_country(call):
    bot.answer_callback_query(call.id)
    bot.edit_message_text(
        "🇦🇲 <b>Հայաստան</b>\n\n🏙 Ընտրիր քաղաքը։",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=city_keyboard(),
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("city:"))
def choose_city(call):
    city = call.data.split(":", 1)[1]
    if city not in CITIES:
        bot.answer_callback_query(
            call.id, "Անվավեր քաղաք։", show_alert=True
        )
        return

    with db() as con:
        con.execute(
            "UPDATE users SET city=? WHERE user_id=?",
            (city, call.from_user.id),
        )

    bot.answer_callback_query(call.id, "Քաղաքն ընտրված է։")
    bot.send_message(
        call.message.chat.id,
        f"✅ Ընտրված քաղաք՝ <b>{city}</b>\n\nԸնտրիր բաժինը։",
        reply_markup=main_keyboard(),
    )


@bot.callback_query_handler(func=lambda c: c.data == "change_city")
def change_city(call):
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "🏙 Ընտրիր քաղաքը։",
        reply_markup=city_keyboard(),
    )


@bot.callback_query_handler(func=lambda c: c.data == "home")
def home(call):
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "🛍 Ընտրիր բաժինը։",
        reply_markup=main_keyboard(),
    )


# =========================================================
# ԱՊՐԱՆՔԻ ՏԵՂԵԿՈՒԹՅՈՒՆՆԵՐ
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data.startswith("product:"))
def show_product(call):
    product_id = call.data.split(":", 1)[1]
    item = PRODUCTS.get(product_id)

    if not item:
        bot.answer_callback_query(
            call.id, "Ապրանքը չի գտնվել։", show_alert=True
        )
        return

    city = get_city(call.from_user.id) or "Նշված չէ"
    discount = item["old_price"] - item["price"]

    message_text = (
        f"☘️ <b>{item['name']}</b>\n\n"
        f"📝 {item['description']}\n"
        f"🏙 Քաղաք՝ {city}\n\n"
        f"💵 Գին՝ <s>{item['old_price']:.2f} $</s> "
        f"<b>{item['price']:.2f} $</b>\n"
        f"🎁 Զեղչ՝ {discount:.2f} $\n"
        f"💰 Հաշվեկշիռ՝ {get_balance(call.from_user.id):.2f} $"
    )

    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        message_text,
        reply_markup=product_keyboard(product_id),
    )


# =========================================================
# ՊԱՏՎԵՐՆԵՐ
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data.startswith("order:"))
def create_order(call):
    product_id = call.data.split(":", 1)[1]

    if product_id not in PRODUCTS:
        bot.answer_callback_query(
            call.id, "Ապրանքը չի գտնվել։", show_alert=True
        )
        return

    city = get_city(call.from_user.id)
    if not city:
        bot.answer_callback_query(
            call.id, "Նախ ընտրիր քաղաքը։", show_alert=True
        )
        bot.send_message(
            call.message.chat.id,
            "🏙 Ընտրիր քաղաքը։",
            reply_markup=city_keyboard(),
        )
        return

    with db() as con:
        cur = con.execute(
            """
            INSERT INTO orders(user_id, product_id, city)
            VALUES(?, ?, ?)
            """,
            (call.from_user.id, product_id, city),
        )
        order_id = cur.lastrowid

    item = PRODUCTS[product_id]
    bot.answer_callback_query(call.id, "Պատվերի հայտը գրանցվեց։")
    bot.send_message(
        call.message.chat.id,
        "✅ <b>Պատվերի հայտը գրանցվեց։</b>\n\n"
        f"🧾 Համար՝ <b>#{order_id}</b>\n"
        f"☘️ Ապրանք՝ {item['name']}\n"
        f"💵 Գին՝ {item['price']:.2f} $\n"
        f"🏙 Քաղաք՝ {city}\n\n"
        "Ադմինը կկապվի ձեզ հետ պատվերը ճշտելու համար։",
    )

    if ADMIN_ID:
        username = call.from_user.username or "չկա"
        bot.send_message(
            ADMIN_ID,
            "📥 <b>ՆՈՐ ՊԱՏՎԵՐԻ ՀԱՅՏ</b>\n\n"
            f"🧾 #{order_id}\n"
            f"👤 ID՝ <code>{call.from_user.id}</code>\n"
            f"Username՝ @{username}\n"
            f"☘️ {item['name']}\n"
            f"💵 {item['price']:.2f} $\n"
            f"🏙 {city}",
            reply_markup=admin_order_keyboard(order_id),
        )


def set_order_status(call, status, user_text):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(
            call.id, "Մուտքն արգելված է։", show_alert=True
        )
        return

    try:
        order_id = int(call.data.split(":", 1)[1])
    except (IndexError, ValueError):
        bot.answer_callback_query(
            call.id, "Սխալ պատվերի համար։", show_alert=True
        )
        return

    with db() as con:
        row = con.execute(
            "SELECT user_id FROM orders WHERE id=?",
            (order_id,),
        ).fetchone()

        if not row:
            bot.answer_callback_query(
                call.id, "Պատվերը չի գտնվել։", show_alert=True
            )
            return

        con.execute(
            "UPDATE orders SET status=? WHERE id=?",
            (status, order_id),
        )

    bot.answer_callback_query(call.id, "Կարգավիճակը թարմացվեց։")
    bot.send_message(
        row[0],
        f"{user_text}\n🧾 Պատվեր՝ #{order_id}",
    )

    if status == "approved" and os.path.isfile(SUCCESS_PHOTO):
        with open(SUCCESS_PHOTO, "rb") as photo:
            bot.send_photo(
                row[0],
                photo,
                caption=f"🎉 Պատվերի հայտը հաստատվել է։ #{order_id}",
            )


@bot.callback_query_handler(func=lambda c: c.data.startswith("approve:"))
def approve(call):
    set_order_status(
        call,
        "approved",
        "✅ Ձեր պատվերի հայտը հաստատվել է։",
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("reject:"))
def reject(call):
    set_order_status(
        call,
        "rejected",
        "❌ Ձեր պատվերի հայտը մերժվել է։ Խնդրում ենք կապվել ադմինի հետ։",
    )


@bot.callback_query_handler(func=lambda c: c.data == "orders")
def my_orders(call):
    with db() as con:
        rows = con.execute(
            """
            SELECT id, product_id, status, created_at
            FROM orders
            WHERE user_id=?
            ORDER BY id DESC
            LIMIT 10
            """,
            (call.from_user.id,),
        ).fetchall()

    if not rows:
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "Դեռ պատվերի հայտեր չունեք։",
        )
        return

    status_names = {
        "pending": "⏳ Սպասում է",
        "approved": "✅ Հաստատված",
        "rejected": "❌ Մերժված",
    }

    text = "📋 <b>ԻՄ ՎԵՐՋԻՆ ՊԱՏՎԵՐՆԵՐԸ</b>\n\n"
    for order_id, product_id, status, created_at in rows:
        name = PRODUCTS.get(product_id, {}).get("name", product_id)
        text += (
            f"🧾 #{order_id} — {name}\n"
            f"📌 {status_names.get(status, status)}\n"
            f"🕒 {created_at}\n\n"
        )

    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, text)


# =========================================================
# ՀԱՇՎԵԿՇԻՌ ԵՎ DASH ՑՈՒՑԱԴՐԱԿԱՆ ՀԱՄԱԼՐՈՒՄ
# =========================================================

@bot.callback_query_handler(func=lambda c: c.data == "balance")
def show_balance(call):
    balance = get_balance(call.from_user.id)
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "💰 <b>ՀԱՃԱԽՈՐԴԻ ՀԱՇՎԵԿՇԻՌ</b>\n\n"
        f"💵 Հաշվեկշիռ՝ <b>{balance:.2f} USD</b>\n\n"
        "ℹ️ Սա ցուցադրական հաշվեկշիռ է։",
    )


@bot.callback_query_handler(func=lambda c: c.data == "topup")
def demo_topup(call):
    bot.answer_callback_query(call.id)

    # Դեմո տարբերակում իրական փոխանցում չի ընդունվում և չի ստուգվում։
    bot.send_message(
        call.message.chat.id,
        "➕ <b>DASH ՀԱՄԱԼՐՈՒՄ — ՑՈՒՑԱԴՐԱԿԱՆ ՌԵԺԻՄ</b>\n\n"
        "Այս բաժինը ցույց է տալիս, թե ինչպես է երևալու համալրման էջը։\n"
        "Այն իրական վճարում չի ընդունում և blockchain գործարքներ չի հաստատում։\n\n"
        f"📥 Ցուցադրական հասցե՝\n<code>{DASH_ADDRESS}</code>\n\n"
        "⚠️ <b>Մի՛ ուղարկեք գումար այս հասցեին այս բոտի միջոցով։</b>\n"
        "💰 Հաշվեկշիռը իրական փոխանցմամբ չի ավելացվում։",
    )


# =========================================================
# ԱԴՄԻՆԻ ՎԻՃԱԿԱԳՐՈՒԹՅՈՒՆ
# =========================================================

@bot.message_handler(commands=["stats"])
def stats(message):
    if message.from_user.id != ADMIN_ID:
        return

    with db() as con:
        users = con.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]
        total = con.execute(
            "SELECT COUNT(*) FROM orders"
        ).fetchone()[0]
        pending = con.execute(
            "SELECT COUNT(*) FROM orders WHERE status='pending'"
        ).fetchone()[0]
        topups = con.execute(
            "SELECT COUNT(*) FROM topups"
        ).fetchone()[0]

    bot.reply_to(
        message,
        "📊 <b>Վիճակագրություն</b>\n"
        f"👥 Հաճախորդներ՝ {users}\n"
        f"🧾 Պատվերի հայտեր՝ {total}\n"
        f"⏳ Սպասման մեջ՝ {pending}\n"
        f"➕ Համալրման դեմո հայտեր՝ {topups}",
    )


# =========================================================
# ՀԱՃԱԽՈՐԴԻ ԿՑՈՐԴՆԵՐԸ՝ ԼՈՒՍԱՆԿԱՐ ԿԱՄ PDF
# =========================================================

@bot.message_handler(content_types=["photo", "document"])
def receive_attachment(message):
    if message.content_type == "document":
        doc = message.document
        if doc.mime_type != "application/pdf":
            bot.reply_to(message, "Ուղարկիր PDF կամ լուսանկար։")
            return
        file_id = doc.file_id
        send_type = "document"
    else:
        file_id = message.photo[-1].file_id
        send_type = "photo"

    if not ADMIN_ID:
        bot.reply_to(
            message,
            "Ադմինի ID-ն դեռ կարգավորված չէ։",
        )
        return

    caption = (
        "📎 <b>Հաճախորդից ստացված կցորդ</b>\n"
        f"👤 ID՝ <code>{message.from_user.id}</code>\n"
        f"Օգտագործողի անուն՝ @{message.from_user.username or 'չկա'}"
    )

    if send_type == "photo":
        bot.send_photo(ADMIN_ID, file_id, caption=caption)
    else:
        bot.send_document(ADMIN_ID, file_id, caption=caption)

    bot.reply_to(message, "✅ Ֆայլը փոխանցվել է ադմինին։")


# =========================================================
# ԳՈՐԾԱՐԿՈՒՄ
# =========================================================

if __name__ == "__main__":
    if TOKEN == "PASTE_BOT_TOKEN" or ADMIN_ID == 0:
        raise SystemExit(
            "Սահմանեք BOT_TOKEN և ADMIN_ID Environment Variables-ը։"
        )

    init_db()
    bot.remove_webhook()

    logger.info("BOT STARTED")

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30,
    )
'''

path = Path("/mnt/data/app.py")
path.write_text(code, encoding="utf-8")
print(f"Պատրաստ է՝ {path}")
