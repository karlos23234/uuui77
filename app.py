
import telebot
import sqlite3
from telebot.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)

# =================================
# SETTINGS
# =================================

TOKEN = "YOUR_BOT_TOKEN"
ADMIN_ID = 123456789

bot = telebot.TeleBot(TOKEN)

db = sqlite3.connect("shop.db", check_same_thread=False)
cursor = db.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    description TEXT,
    price REAL,
    photo TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    balance REAL DEFAULT 0
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    product_id INTEGER,
    status TEXT DEFAULT 'pending'
)
""")

db.commit()

states = {}

# =================================
# DATABASE
# =================================

def execute(query, params=()):
    cursor.execute(query, params)
    db.commit()
    return cursor

def register_user(user_id):
    execute(
        "INSERT OR IGNORE INTO users(id) VALUES(?)",
        (user_id,)
    )

def get_balance(user_id):
    row = execute(
        "SELECT balance FROM users WHERE id=?",
        (user_id,)
    ).fetchone()
    return row[0] if row else 0

# =================================
# KEYBOARDS
# =================================

def main_menu(user_id):
    kb = ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )

    kb.add(
        KeyboardButton("🛍️ Խանութ"),
        KeyboardButton("👤 Իմ հաշիվը"),
        KeyboardButton("💳 Լիցքավորում"),
        KeyboardButton("📦 Իմ պատվերները"),
        KeyboardButton("🎧 Աջակցություն")
    )

    if user_id == ADMIN_ID:
        kb.add(KeyboardButton("⚙️ Ադմին"))

    return kb

# =================================
# START
# =================================

@bot.message_handler(commands=["start"])
def start(message):
    uid = message.from_user.id
    register_user(uid)

    bot.send_message(
        uid,
        "🎉 Բարի գալուստ մեր խանութ։\n\n"
        "🛍️ Ընտրեք անհրաժեշտ բաժինը ներքևի մենյուից։",
        reply_markup=main_menu(uid)
    )

# =================================
# SHOP
# =================================

@bot.message_handler(func=lambda m: m.text == "🛍️ Խանութ")
def shop(message):

    products = execute(
        "SELECT id,name,price,photo FROM products"
    ).fetchall()

    if not products:
        bot.send_message(
            message.chat.id,
            "📦 Այս պահին ապրանքներ չկան։"
        )
        return

    for pid, name, price, photo in products:

        kb = InlineKeyboardMarkup()
        kb.add(
            InlineKeyboardButton(
                "🛒 Ընտրել",
                callback_data=f"buy_{pid}"
            )
        )

        caption = (
            f"📦 {name}\n\n"
            f"💰 Գին՝ {price:.2f} USD"
        )

        if photo:
            bot.send_photo(
                message.chat.id,
                photo,
                caption=caption,
                reply_markup=kb
            )
        else:
            bot.send_message(
                message.chat.id,
                caption,
                reply_markup=kb
            )

# =================================
# PRODUCT ORDER
# =================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("buy_")
)
def buy(call):

    uid = call.from_user.id
    pid = int(call.data.split("_")[1])

    product = execute(
        "SELECT name,price FROM products WHERE id=?",
        (pid,)
    ).fetchone()

    if not product:
        bot.answer_callback_query(
            call.id,
            "Ապրանքը գտնված չէ։"
        )
        return

    name, price = product

    execute(
        "INSERT INTO orders(user_id,product_id) VALUES(?,?)",
        (uid, pid)
    )

    order_id = cursor.lastrowid

    bot.answer_callback_query(
        call.id,
        "Պատվերը գրանցվեց։"
    )

    bot.send_message(
        uid,
        f"✅ Պատվերը գրանցված է։\n\n"
        f"📦 Ապրանք՝ {name}\n"
        f"💰 Գին՝ {price:.2f} USD\n"
        f"🆔 Պատվեր՝ #{order_id}\n"
        f"⏳ Կարգավիճակ՝ սպասման մեջ։"
    )

    bot.send_message(
        ADMIN_ID,
        f"📦 ՆՈՐ ՊԱՏՎԵՐ\n\n"
        f"👤 Հաճախորդ՝ {uid}\n"
        f"📦 Ապրանք՝ {name}\n"
        f"💰 Գին՝ {price:.2f} USD\n"
        f"🆔 Պատվեր՝ #{order_id}"
    )

# =================================
# ACCOUNT
# =================================

@bot.message_handler(func=lambda m: m.text == "👤 Իմ հաշիվը")
def account(message):

    uid = message.from_user.id
    register_user(uid)

    balance = get_balance(uid)

    bot.send_message(
        uid,
        f"👤 ԱՆՁՆԱԿԱՆ ՀԱՇԻՎ\n\n"
        f"🆔 ID՝ {uid}\n"
        f"💰 Հաշվեկշիռ՝ {balance:.2f} USD"
    )

# =================================
# TOP UP REQUEST
# =================================

@bot.message_handler(func=lambda m: m.text == "💳 Լիցքավորում")
def topup(message):

    bot.send_message(
        message.chat.id,
        "💳 Հաշվի համալրման համար կապ հաստատեք "
        "մեր ադմինի հետ։\n\n"
        "Վճարումը հաստատվում է միայն ստուգումից հետո։"
    )

# =================================
# ORDER HISTORY
# =================================

@bot.message_handler(
    func=lambda m: m.text == "📦 Իմ պատվերները"
)
def history(message):

    orders = execute("""
        SELECT orders.id, products.name, orders.status
        FROM orders
        JOIN products ON products.id=orders.product_id
        WHERE orders.user_id=?
        ORDER BY orders.id DESC
    """, (message.from_user.id,)).fetchall()

    if not orders:
        bot.send_message(
            message.chat.id,
            "📦 Դեռ պատվերներ չունեք։"
        )
        return

    text = "📦 ՁԵՐ ՊԱՏՎԵՐՆԵՐԸ\n\n"

    for oid, name, status in orders:
        text += (
            f"🆔 #{oid}\n"
            f"📦 {name}\n"
            f"📌 {status}\n\n"
        )

    bot.send_message(message.chat.id, text)

# =================================
# SUPPORT
# =================================

@bot.message_handler(func=lambda m: m.text == "🎧 Աջակցություն")
def support(message):
    bot.send_message(
        message.chat.id,
        "🎧 Աջակցության համար գրեք ադմինին։"
    )

# =================================
# ADMIN PANEL
# =================================

@bot.message_handler(func=lambda m: m.text == "⚙️ Ադմին")
def admin_panel(message):

    if message.from_user.id != ADMIN_ID:
        return

    kb = InlineKeyboardMarkup(row_width=1)

    kb.add(
        InlineKeyboardButton(
            "➕ Ավելացնել ապրանք",
            callback_data="admin_add"
        ),
        InlineKeyboardButton(
            "📋 Ապրանքների ցանկ",
            callback_data="admin_list"
        ),
        InlineKeyboardButton(
            "👥 Հաճախորդներ",
            callback_data="admin_users"
        ),
        InlineKeyboardButton(
            "📦 Պատվերներ",
            callback_data="admin_orders"
        )
    )

    bot.send_message(
        message.chat.id,
        "⚙️ ԱԴՄԻՆԻ ԿԱՌԱՎԱՐՄԱՆ ՎԱՀԱՆԱԿ",
        reply_markup=kb
    )

# =================================
# ADMIN CALLBACKS
# =================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("admin_")
)
def admin_callbacks(call):

    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(
            call.id,
            "Մուտքն արգելված է։"
        )
        return

    action = call.data

    if action == "admin_add":
        states[ADMIN_ID] = {"step": "name"}
        bot.send_message(
            ADMIN_ID,
            "✏️ Գրեք ապրանքի անվանումը։"
        )

    elif action == "admin_list":

        products = execute(
            "SELECT id,name,price FROM products"
        ).fetchall()

        if not products:
            bot.send_message(ADMIN_ID, "Ապրանքներ չկան։")
            return

        for pid, name, price in products:

            kb = InlineKeyboardMarkup()
            kb.add(
                InlineKeyboardButton(
                    "🗑️ Ջնջել",
                    callback_data=f"remove_{pid}"
                )
            )

            bot.send_message(
                ADMIN_ID,
                f"#{pid} — {name}\n💰 {price} USD",
                reply_markup=kb
            )

    elif action == "admin_users":

        users = execute(
            "SELECT id,balance FROM users"
        ).fetchall()

        text = "👥 ՀԱՃԱԽՈՐԴՆԵՐ\n\n"

        for uid, balance in users:
            text += f"ID: {uid} | {balance:.2f} USD\n"

        bot.send_message(ADMIN_ID, text[:4000])

    elif action == "admin_orders":

        orders = execute("""
            SELECT orders.id, orders.user_id,
                   products.name, orders.status
            FROM orders
            JOIN products ON products.id=orders.product_id
            ORDER BY orders.id DESC
        """).fetchall()

        for oid, uid, name, status in orders:

            kb = InlineKeyboardMarkup()
            kb.add(
                InlineKeyboardButton(
                    "✅ Հաստատել",
                    callback_data=f"approve_{oid}"
                ),
                InlineKeyboardButton(
                    "❌ Մերժել",
                    callback_data=f"reject_{oid}"
                )
            )

            bot.send_message(
                ADMIN_ID,
                f"Պատվեր #{oid}\n"
                f"Հաճախորդ՝ {uid}\n"
                f"Ապրանք՝ {name}\n"
                f"Կարգավիճակ՝ {status}",
                reply_markup=kb
            )

    bot.answer_callback_query(call.id)

# =================================
# ADD PRODUCT STEPS
# =================================

@bot.message_handler(
    func=lambda m: (
        m.from_user.id == ADMIN_ID
        and isinstance(states.get(ADMIN_ID), dict)
    ),
    content_types=["text", "photo"]
)
def add_product_steps(message):

    state = states.get(ADMIN_ID)

    if not state:
        return

    step = state["step"]

    if step == "name" and message.content_type == "text":

        state["name"] = message.text.strip()
        state["step"] = "description"

        bot.send_message(
            ADMIN_ID,
            "📝 Գրեք ապրանքի նկարագրությունը։"
        )

    elif step == "description" and message.content_type == "text":

        state["description"] = message.text.strip()
        state["step"] = "price"

        bot.send_message(
            ADMIN_ID,
            "💰 Գրեք գինը USD-ով։"
        )

    elif step == "price" and message.content_type == "text":

        try:
            price = float(message.text)

            if price <= 0:
                raise ValueError

            state["price"] = price
            state["step"] = "photo"

            bot.send_message(
                ADMIN_ID,
                "📸 Ուղարկեք ապրանքի նկարը։"
            )

        except ValueError:
            bot.send_message(
                ADMIN_ID,
                "❌ Գրեք ճիշտ գին։"
            )

    elif step == "photo" and message.content_type == "photo":

        photo = message.photo[-1].file_id

        execute("""
            INSERT INTO products(name,description,price,photo)
            VALUES(?,?,?,?)
        """, (
            state["name"],
            state["description"],
            state["price"],
            photo
        ))

        del states[ADMIN_ID]

        bot.send_message(
            ADMIN_ID,
            "✅ Ապրանքը հաջողությամբ ավելացվեց։"
        )

# =================================
# DELETE PRODUCT
# =================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith("remove_")
)
def remove_product(call):

    if call.from_user.id != ADMIN_ID:
        return

    pid = int(call.data.split("_")[1])

    execute(
        "DELETE FROM products WHERE id=?",
        (pid,)
    )

    bot.answer_callback_query(
        call.id,
        "Ապրանքը ջնջվեց։"
    )

    bot.edit_message_text(
        "🗑️ Ապրանքը հեռացվել է կատալոգից։",
        call.message.chat.id,
        call.message.message_id
    )

# =================================
# APPROVE / REJECT
# =================================

@bot.callback_query_handler(
    func=lambda c: (
        c.data.startswith("approve_")
        or c.data.startswith("reject_")
    )
)
def order_status(call):

    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(
            call.id,
            "Մուտքն արգելված է։"
        )
        return

    approve = call.data.startswith("approve_")
    oid = int(call.data.split("_")[1])

    order = execute(
        "SELECT user_id,status FROM orders WHERE id=?",
        (oid,)
    ).fetchone()

    if not order or order[1] != "pending":
        bot.answer_callback_query(
            call.id,
            "Պատվերն արդեն մշակվել է։"
        )
        return

    uid = order[0]
    status = "approved" if approve else "rejected"

    execute(
        "UPDATE orders SET status=? WHERE id=?",
        (status, oid)
    )

    bot.send_message(
        uid,
        f"📦 Պատվեր #{oid}\n"
        + (
            "✅ Ձեր պատվերը հաստատվել է։"
            if approve else
            "❌ Ձեր պատվերը մերժվել է։"
        )
    )

    bot.answer_callback_query(
        call.id,
        "Գործողությունը կատարվեց։"
    )

# =================================
# START BOT
# =================================

print("BOT STARTED")

bot.infinity_polling(
    skip_pending=True,
    timeout=30,
    long_polling_timeout=30
)
