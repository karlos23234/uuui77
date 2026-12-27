
import os
import sqlite3
import logging
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from datetime import datetime

# ==============================
# SETTINGS
# ==============================

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = "shop.db"

if not TOKEN:
    raise ValueError("BOT_TOKEN is missing")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

logging.basicConfig(level=logging.INFO)

# ==============================
# DATABASE
# ==============================

def connect():
    return sqlite3.connect(DB)

def init_db():
    with connect() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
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
        CREATE TABLE IF NOT EXISTS customers (
            user_id INTEGER PRIMARY KEY,
            balance REAL DEFAULT 0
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
        INSERT INTO settings VALUES (?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """, (key, str(value)))

# ==============================
# USER STATE
# ==============================

states = {}

def admin(user_id):
    return user_id == ADMIN_ID

# ==============================
# KEYBOARDS
# ==============================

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
        InlineKeyboardButton("2E", callback_data="size:2E"),
        InlineKeyboardButton("1E", callback_data="size:1E")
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
        )
    )

    return kb

# ==============================
# START
# ==============================

@bot.message_handler(commands=["start"])
def start(message):

    kb = InlineKeyboardMarkup()

    kb.add(
        InlineKeyboardButton(
            "🍋 Պատվիրել",
            callback_data="order"
        )
    )

    bot.send_message(
        message.chat.id,
        "☘️ <b>Բարի գալուստ մեր խանութ։</b>\n\n"
        "Խնդրում ենք ընտրել անհրաժեշտ բաժինը։",
        reply_markup=kb
    )

# ==============================
# ORDER
# ==============================

@bot.callback_query_handler(func=lambda c: c.data == "order")
def order(call):

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        "🏙 <b>Ընտրեք ձեր քաղաքը կամ տեղանքը։</b>",
        reply_markup=cities()
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("city:"))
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

@bot.callback_query_handler(func=lambda c: c.data.startswith("size:"))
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

    price = float(
        setting("price_2e" if selected == "2E" else "price_1e")
    )

    city_name = states[user_id]["city"]

    with connect() as con:
        cur = con.execute("""
        INSERT INTO orders
        (user_id, username, city, product, size, price, created)
        VALUES (?,?,?,?,?,?,?)
        """, (
            user_id,
            call.from_user.username or "",
            city_name,
            "Լիմոն",
            selected,
            price,
            datetime.now().isoformat()
        ))

        order_id = cur.lastrowid

    states.pop(user_id, None)

    kb = InlineKeyboardMarkup()

    kb.add(
        InlineKeyboardButton(
            "📩 Կապվել ադմինի հետ",
            url="https://t.me/"
        )
    )

    bot.send_message(
        call.message.chat.id,
        f"🧾 <b>Պատվեր #{order_id}</b>\n\n"
        f"🍋 Ապրանք՝ Լիմոն\n"
        f"📍 Տեղանք՝ {city_name}\n"
        f"📦 Չափ՝ {selected}\n"
        f"💵 Գին՝ ${price:.2f}\n\n"
        "⏳ Պատվերը սպասում է վճարման հաստատմանը։\n\n"
        "Վճարման մանրամասները տրամադրվում են "
        "միայն միացված վճարային համակարգի միջոցով։",
        reply_markup=kb
    )

    try:
        bot.send_message(
            ADMIN_ID,
            f"🆕 <b>Նոր պատվեր #{order_id}</b>\n\n"
            f"👤 Հաճախորդ՝ {user_id}\n"
            f"📍 Տեղանք՝ {city_name}\n"
            f"📦 Չափ՝ {selected}\n"
            f"💵 Գին՝ ${price:.2f}\n\n"
            f"Հաստատելու համար՝ /paid {order_id}"
        )
    except Exception:
        logging.exception("Admin notification failed")

# ==============================
# PAYMENT CONFIRMATION
# ==============================

@bot.message_handler(commands=["paid"])
def paid(message):

    if not admin(message.from_user.id):
        return

    parts = message.text.split()

    if len(parts) != 2 or not parts[1].isdigit():
        bot.reply_to(message, "Օգտագործեք՝ /paid 123")
        return

    order_id = int(parts[1])

    with connect() as con:

        order = con.execute(
            "SELECT * FROM orders WHERE id=?",
            (order_id,)
        ).fetchone()

        if not order:
            bot.reply_to(message, "❌ Պատվերը չի գտնվել։")
            return

        if order[7] == "paid":
            bot.reply_to(message, "Այս պատվերն արդեն հաստատված է։")
            return

        con.execute(
            "UPDATE orders SET status='paid' WHERE id=?",
            (order_id,)
        )

        con.execute("""
        INSERT INTO customers(user_id,balance)
        VALUES (?,0)
        ON CONFLICT(user_id) DO NOTHING
        """, (order[1],))

    photo = setting("photo")

    caption = (
        "✅ <b>Վճարումը հաստատված է։</b>\n\n"
        f"🧾 Պատվեր՝ #{order_id}\n"
        "🍋 Ապրանք՝ Լիմոն\n"
        f"📦 Չափ՝ {order[5]}\n"
        f"💵 Գին՝ ${order[6]:.2f}\n\n"
        "Շնորհակալություն պատվերի համար։"
    )

    if photo:
        bot.send_photo(
            order[1],
            photo,
            caption=caption
        )
    else:
        bot.send_message(
            order[1],
            caption + "\n\n📸 Նկարը դեռ ավելացված չէ։"
        )

    bot.reply_to(
        message,
        f"✅ Պատվեր #{order_id} հաստատվեց։"
    )

# ==============================
# ADMIN PANEL
# ==============================

@bot.message_handler(commands=["admin"])
def admin_start(message):

    if not admin(message.from_user.id):
        return

    bot.send_message(
        message.chat.id,
        "👨‍💻 <b>Ադմինիստրատորի վահանակ</b>",
        reply_markup=admin_menu()
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("admin_"))
def admin_actions(call):

    if not admin(call.from_user.id):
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
            "🗑 Լիմոնի նկարը ջնջվեց։"
        )

    elif call.data == "admin_orders":

        with connect() as con:
            rows = con.execute(
                "SELECT id,user_id,city,size,price,status "
                "FROM orders ORDER BY id DESC LIMIT 15"
            ).fetchall()

        if not rows:
            bot.send_message(
                call.message.chat.id,
                "Պատվերներ դեռ չկան։"
            )
            return

        text = "📦 <b>Վերջին պատվերները</b>\n\n"

        for row in rows:
            text += (
                f"#{row[0]} | {row[5]}\n"
                f"👤 {row[1]}\n"
                f"📍 {row[2]}\n"
                f"📦 {row[3]}\n"
                f"💵 ${row[4]:.2f}\n\n"
            )

        bot.send_message(call.message.chat.id, text)

    elif call.data == "admin_prices":

        states[call.from_user.id] = {
            "action": "prices"
        }

        bot.send_message(
            call.message.chat.id,
            "Ուղարկեք նոր գինը այս ձևով՝\n\n"
            "<code>1E 5.00</code>\n"
            "կամ\n"
            "<code>2E 9.00</code>"
        )

# ==============================
# ADMIN PHOTO UPLOAD
# ==============================

@bot.message_handler(content_types=["photo"])
def receive_photo(message):

    if not admin(message.from_user.id):
        return

    state = states.get(message.from_user.id, {})

    if state.get("action") != "photo":
        return

    photo_id = message.photo[-1].file_id

    save_setting("photo", photo_id)

    states.pop(message.from_user.id, None)

    bot.reply_to(
        message,
        "✅ Լիմոնի նկարը հաջողությամբ պահպանվեց։\n\n"
        "Վճարումը հաստատվելուց հետո բոտը "
        "ավտոմատ կուղարկի այս նկարը հաճախորդին։"
    )

# ==============================
# ADMIN PRICE UPDATE
# ==============================

@bot.message_handler(
    func=lambda m: states.get(m.from_user.id, {}).get("action") == "prices"
)
def receive_price(message):

    if not admin(message.from_user.id):
        return

    parts = message.text.split()

    if len(parts) != 2 or parts[0].upper() not in ("1E", "2E"):
        bot.reply_to(message, "Օրինակ՝ 1E 5.00")
        return

    try:
        price = float(parts[1])
        if price <= 0:
            raise ValueError
    except ValueError:
        bot.reply_to(message, "❌ Սխալ գին։")
        return

    key = "price_1e" if parts[0].upper() == "1E" else "price_2e"

    save_setting(key, price)

    states.pop(message.from_user.id, None)

    bot.reply_to(
        message,
        f"✅ Նոր գինը պահպանվեց՝ ${price:.2f}"
    )

# ==============================
# RUN
# ==============================

if __name__ == "__main__":
    init_db()
    logging.info("Lemon shop bot started")
    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
