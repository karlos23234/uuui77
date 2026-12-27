import os
import sqlite3
import logging
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

TOKEN = os.getenv("BOT_TOKEN", "PASTE_BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH = "shop.db"
SUCCESS_PHOTO = "success.jpg"

CITIES = [
    "Bangladesh", "3-րդ մաս", "Կոմիտաս",
    "Զեյթուն", "Մասիվ", "Աջափնյակ", "Էրեբունի"
]

PRODUCTS = {
    "toy_car": {
        "name": "Խաղալիք Ավտո 🚗",
        "old_price": 35.00,
        "price": 27.00,
        "description": "Խաղալիք ավտոմեքենա"
    }
}

logging.basicConfig(level=logging.INFO)
bot = telebot.TeleBot(TOKEN, parse_mode="HTML")


def db():
    return sqlite3.connect(DB_PATH)


def init_db():
    con = db()
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            city TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_id TEXT NOT NULL,
            city TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    con.commit()
    con.close()


def register_user(user):
    con = db()
    con.execute(
        "INSERT OR IGNORE INTO users(user_id, username) VALUES(?, ?)",
        (user.id, user.username or "")
    )
    con.commit()
    con.close()


def get_city(user_id):
    con = db()
    row = con.execute(
        "SELECT city FROM users WHERE user_id=?", (user_id,)
    ).fetchone()
    con.close()
    return row[0] if row else None


def country_keyboard():
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("🇦🇲 Հայաստան", callback_data="country:am"))
    return kb


def city_keyboard():
    kb = InlineKeyboardMarkup(row_width=2)
    for city in CITIES:
        kb.add(InlineKeyboardButton("📍 " + city, callback_data="city:" + city))
    return kb


def main_keyboard():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("🚗 Խաղալիք Ավտո", callback_data="product:toy_car"))
    kb.add(InlineKeyboardButton("📋 Իմ պատվերները", callback_data="orders"))
    kb.add(InlineKeyboardButton("🏙 Փոխել քաղաքը", callback_data="change_city"))
    return kb


def product_keyboard():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("🛒 Պատվիրել", callback_data="order:toy_car"))
    kb.add(InlineKeyboardButton("⬅️ Վերադառնալ", callback_data="home"))
    return kb


@bot.message_handler(commands=["start"])
def start(message):
    register_user(message.from_user)
    bot.send_message(
        message.chat.id,
        "🌍 <b>Բարի գալուստ։ Ընտրիր երկիրը։</b>",
        reply_markup=country_keyboard()
    )


@bot.callback_query_handler(func=lambda c: c.data == "country:am")
def choose_country(call):
    bot.answer_callback_query(call.id)
    bot.edit_message_text(
        "🌍 Страна: 🇦🇲 Армения\n\n🏙 Выбери город:",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=city_keyboard()
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("city:"))
def choose_city(call):
    city = call.data.split(":", 1)[1]
    if city not in CITIES:
        bot.answer_callback_query(call.id, "Անվավեր քաղաք։", show_alert=True)
        return
    con = db()
    con.execute("UPDATE users SET city=? WHERE user_id=?", (city, call.from_user.id))
    con.commit()
    con.close()
    bot.answer_callback_query(call.id, "Քաղաքն ընտրված է։")
    bot.send_message(
        call.message.chat.id,
        f"✅ Ընտրված քաղաք՝ <b>{city}</b>\n\nԸնտրիր բաժինը։",
        reply_markup=main_keyboard()
    )


@bot.callback_query_handler(func=lambda c: c.data == "change_city")
def change_city(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "🏙 Ընտրիր քաղաքը։", reply_markup=city_keyboard())


@bot.callback_query_handler(func=lambda c: c.data == "home")
def home(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "🛍 Ընտրիր բաժինը։", reply_markup=main_keyboard())


@bot.callback_query_handler(func=lambda c: c.data.startswith("product:"))
def show_product(call):
    product_id = call.data.split(":", 1)[1]
    item = PRODUCTS.get(product_id)
    if not item:
        bot.answer_callback_query(call.id, "Ապրանքը չի գտնվել։", show_alert=True)
        return
    city = get_city(call.from_user.id) or "Նշված չէ"
    text = (
        f"🚗 <b>{item['name']}</b>\n\n"
        f"📝 {item['description']}\n"
        f"🏙 Քաղաք՝ {city}\n\n"
        f"💵 Գին՝ <s>{item['old_price']:.2f} $</s> "
        f"<b>{item['price']:.2f} $</b>\n"
        f"🎁 Զեղչ՝ {item['old_price'] - item['price']:.2f} $"
    )
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, text, reply_markup=product_keyboard())


@bot.callback_query_handler(func=lambda c: c.data.startswith("order:"))
def create_order(call):
    product_id = call.data.split(":", 1)[1]
    if product_id not in PRODUCTS:
        bot.answer_callback_query(call.id, "Ապրանքը չի գտնվել.", show_alert=True)
        return
    city = get_city(call.from_user.id)
    if not city:
        bot.answer_callback_query(call.id, "Նախ ընտրիր քաղաքը։", show_alert=True)
        bot.send_message(call.message.chat.id, "🏙 Ընտրիր քաղաքը։", reply_markup=city_keyboard())
        return

    con = db()
    cur = con.cursor()
    cur.execute(
        "INSERT INTO orders(user_id, product_id, city) VALUES(?, ?, ?)",
        (call.from_user.id, product_id, city)
    )
    order_id = cur.lastrowid
    con.commit()
    con.close()

    item = PRODUCTS[product_id]
    bot.answer_callback_query(call.id, "Պատվերը գրանցվեց։")
    bot.send_message(
        call.message.chat.id,
        f"✅ <b>Պատվերի հայտը գրանցվեց։</b>\n\n"
        f"🧾 Համար՝ <b>#{order_id}</b>\n"
        f"🚗 Ապրանք՝ {item['name']}\n"
        f"💵 Գին՝ {item['price']:.2f} $\n"
        f"🏙 Քաղաք՝ {city}\n\n"
        f"Ադմինը կկապվի ձեզ հետ պատվերը ճշտելու համար։"
    )

    if ADMIN_ID:
        username = call.from_user.username or "չկա"
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("✅ Հաստատել հայտը", callback_data=f"approve:{order_id}"))
        kb.add(InlineKeyboardButton("❌ Մերժել հայտը", callback_data=f"reject:{order_id}"))
        bot.send_message(
            ADMIN_ID,
            f"📥 <b>ՆՈՐ ՊԱՏՎԵՐԻ ՀԱՅՏ</b>\n\n"
            f"🧾 #{order_id}\n👤 ID՝ <code>{call.from_user.id}</code>\n"
            f"Username՝ @{username}\n🚗 {item['name']}\n"
            f"💵 {item['price']:.2f} $\n🏙 {city}",
            reply_markup=kb
        )


def set_order_status(call, status, user_text):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Մուտքն արգելված է։", show_alert=True)
        return
    try:
        order_id = int(call.data.split(":")[1])
    except (IndexError, ValueError):
        bot.answer_callback_query(call.id, "Սխալ պատվերի համար։", show_alert=True)
        return
    con = db()
    row = con.execute("SELECT user_id FROM orders WHERE id=?", (order_id,)).fetchone()
    if not row:
        con.close()
        bot.answer_callback_query(call.id, "Պատվերը չի գտնվել։", show_alert=True)
        return
    con.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
    con.commit()
    con.close()
    bot.answer_callback_query(call.id, "Կարգավիճակը թարմացվեց։")
    bot.send_message(row[0], f"{user_text}\n🧾 Պատվեր՝ #{order_id}")
    if status == "approved" and os.path.isfile(SUCCESS_PHOTO):
        with open(SUCCESS_PHOTO, "rb") as photo:
            bot.send_photo(row[0], photo, caption=f"🎉 Պատվերի հայտը հաստատվել է։ #{order_id}")


@bot.callback_query_handler(func=lambda c: c.data.startswith("approve:"))
def approve(call):
    set_order_status(call, "approved", "✅ Ձեր պատվերի հայտը հաստատվել է։")


@bot.callback_query_handler(func=lambda c: c.data.startswith("reject:"))
def reject(call):
    set_order_status(call, "rejected", "❌ Ձեր պատվերի հայտը մերժվել է։ Խնդրում ենք կապվել ադմինի հետ։")


@bot.callback_query_handler(func=lambda c: c.data == "orders")
def my_orders(call):
    con = db()
    rows = con.execute(
        "SELECT id, product_id, status, created_at FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
        (call.from_user.id,)
    ).fetchall()
    con.close()
    if not rows:
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Դեռ պատվերի հայտեր չունեք։")
        return
    status_names = {"pending": "⏳ Սպասում է", "approved": "✅ Հաստատված", "rejected": "❌ Մերժված"}
    text = "📋 <b>ԻՄ ՎԵՐՋԻՆ ՊԱՏՎԵՐՆԵՐԸ</b>\n\n"
    for order_id, product_id, status, created_at in rows:
        name = PRODUCTS.get(product_id, {}).get("name", product_id)
        text += f"🧾 #{order_id} — {name}\n📌 {status_names.get(status, status)}\n🕒 {created_at}\n\n"
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, text)


@bot.message_handler(commands=["stats"])
def stats(message):
    if message.from_user.id != ADMIN_ID:
        return
    con = db()
    users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total = con.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    pending = con.execute("SELECT COUNT(*) FROM orders WHERE status='pending'").fetchone()[0]
    con.close()
    bot.reply_to(
        message,
        f"📊 <b>Վիճակագրություն</b>\n👥 Հաճախորդներ՝ {users}\n"
        f"🧾 Հայտեր՝ {total}\n⏳ Սպասման մեջ՝ {pending}"
    )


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
        bot.reply_to(message, "Ադմինի ID-ն դեռ կարգավորված չէ։")
        return

    caption = (
        f"📎 <b>Հաճախորդից ստացված կցորդ</b>\n"
        f"👤 ID՝ <code>{message.from_user.id}</code>\n"
        f"Օգտագործողի անուն՝ @{message.from_user.username or 'չկա'}"
    )
    if send_type == "photo":
        bot.send_photo(ADMIN_ID, file_id, caption=caption)
    else:
        bot.send_document(ADMIN_ID, file_id, caption=caption)
    bot.reply_to(message, "✅ Ֆայլը փոխանցվել է ադմինին։")


if __name__ == "__main__":
    if TOKEN == "PASTE_BOT_TOKEN" or ADMIN_ID == 0:
        raise SystemExit("Սահմանեք BOT_TOKEN և ADMIN_ID Environment Variables-ը։")

    init_db()

    # Հեռացնում ենք Telegram Webhook-ը
    bot.remove_webhook()

    logging.info("BOT STARTED")

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
