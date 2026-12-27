import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
base = os.path.join(BASE_DIR, "data")

os.makedirs(base, exist_ok=True)

files = {}

files["bot.py"] = r'''import os
import sqlite3
import logging
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

# =========================================================
# DASH DEMO BOT — TEST ONLY
# No real cryptocurrency transfers or real-money payments.
# =========================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_PATH = os.getenv("DB_PATH", "dash_demo.sqlite3")
PORT = int(os.getenv("PORT", "10000"))

if not TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is required.")
if not ADMIN_ID:
    raise RuntimeError("ADMIN_ID environment variable is required.")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("dash-demo")

CITIES = {
    "Երևան": ["Շենգավիթ", "Կենտրոն", "Մալաթիա", "Աջափնյակ", "Ավան", "Նոր Նորք",
             "Էրեբունի", "Արաբկիր", "Դավթաշեն", "Քանաքեռ-Զեյթուն", "Նուբարաշեն"],
    "Արագածոտն": ["Աշտարակ", "Ապարան", "Թալին"],
    "Արարատ": ["Արտաշատ", "Մասիս", "Արարատ", "Վեդի"],
    "Արմավիր": ["Էջմիածին", "Արմավիր", "Մեծամոր"],
    "Գեղարքունիք": ["Գավառ", "Սևան", "Մարտունի", "Վարդենիս"],
    "Կոտայք": ["Աբովյան", "Հրազդան", "Չարենցավան", "Եղվարդ"],
    "Լոռի": ["Վանաձոր", "Սպիտակ", "Ալավերդի", "Ստեփանավան"],
    "Շիրակ": ["Գյումրի", "Արթիկ", "Մարալիկ"],
    "Սյունիք": ["Կապան", "Գորիս", "Սիսիան", "Մեղրի"],
    "Տավուշ": ["Իջևան", "Դիլիջան", "Բերդ", "Նոյեմբերյան"],
    "Վայոց ձոր": ["Եղեգնաձոր", "Վայք", "Ջերմուկ"]
}

DEFAULT_PRODUCTS = [
    ("Լիմոն", 8.00, 9.00, "🍋", ""),
    ("Թեյ", 5.00, 7.00, "🍵", ""),
    ("Խաղալիք ավտո", 10.00, 14.00, "🚗", "")
]

user_state = {}
user_temp = {}

def db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            first_name TEXT DEFAULT '',
            balance REAL DEFAULT 100.0,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price_1e REAL NOT NULL,
            price_2e REAL NOT NULL,
            emoji TEXT DEFAULT '📦',
            photo_file_id TEXT DEFAULT '',
            active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            city TEXT NOT NULL,
            size TEXT NOT NULL,
            price REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Սպասման մեջ',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS topups(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Սպասման մեջ',
            created_at TEXT NOT NULL
        );
        """)
        count = con.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if count == 0:
            con.executemany(
                "INSERT INTO products(name,price_1e,price_2e,emoji,photo_file_id) VALUES(?,?,?,?,?)",
                DEFAULT_PRODUCTS
            )

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")

def ensure_user(message):
    with db() as con:
        con.execute("""
        INSERT INTO users(user_id,username,first_name,created_at)
        VALUES(?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, first_name=excluded.first_name
        """, (message.from_user.id, message.from_user.username or "",
              message.from_user.first_name or "", now()))

def is_admin(user_id):
    return user_id == ADMIN_ID

def main_menu(user_id):
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("🍋 Ապրանքներ", callback_data="products"),
        InlineKeyboardButton("🛒 Իմ պատվերները", callback_data="myorders"),
        InlineKeyboardButton("💰 Հաշվեկշիռ", callback_data="balance"),
        InlineKeyboardButton("➕ DEMO համալրում", callback_data="topup"),
        InlineKeyboardButton("💎 DASH փոխարժեք", callback_data="rate"),
        InlineKeyboardButton("ℹ️ Օգնություն", callback_data="help")
    )
    if is_admin(user_id):
        kb.add(InlineKeyboardButton("👨‍💻 Ադմին վահանակ", callback_data="admin"))
    return kb

def send_home(chat_id, user_id, edit_message_id=None):
    text = ("Բարի գալուստ <b>DASH 🧾 DEMO</b>\n\n"
            "Ընտրեք անհրաժեշտ բաժինը։\n"
            "🧪 Սա փորձնական տարբերակ է․ հաշվեկշիռը վիրտուալ է։ "
            "Իրական փոխանցումներ չեն կատարվում։")
    if edit_message_id:
        bot.edit_message_text(text, chat_id, edit_message_id, reply_markup=main_menu(user_id))
    else:
        bot.send_message(chat_id, text, reply_markup=main_menu(user_id))

def back_kb():
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("⬅️ Գլխավոր մենյու", callback_data="home"))
    return kb

def get_rate():
    # Public market-data lookup only; no wallet or transaction functionality.
    try:
        r = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "dash", "vs_currencies": "usd"},
            timeout=8,
            headers={"accept": "application/json"}
        )
        r.raise_for_status()
        price = float(r.json()["dash"]["usd"])
        return price, "CoinGecko"
    except Exception as e:
        log.warning("DASH rate lookup failed: %s", e)
        return None, "API-ն ժամանակավորապես անհասանելի է"

def admin_menu():
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("📦 Պատվերներ", callback_data="adm_orders"),
        InlineKeyboardButton("➕ Համալրման հայտեր", callback_data="adm_topups"),
        InlineKeyboardButton("👥 Հաճախորդներ", callback_data="adm_users"),
        InlineKeyboardButton("🖼 Ապրանքների նկարներ", callback_data="adm_photos"),
        InlineKeyboardButton("➕ Ավելացնել ապրանք", callback_data="adm_add_product"),
        InlineKeyboardButton("✏️ Փոփոխել ապրանք", callback_data="adm_edit_product"),
        InlineKeyboardButton("🗑 Հեռացնել ապրանք", callback_data="adm_delete_product"),
        InlineKeyboardButton("⬅️ Գլխավոր մենյու", callback_data="home")
    )
    return kb

def list_products():
    with db() as con:
        return con.execute("SELECT * FROM products WHERE active=1 ORDER BY id").fetchall()

@bot.message_handler(commands=["start"])
def start(message):
    ensure_user(message)
    user_state.pop(message.from_user.id, None)
    user_temp.pop(message.from_user.id, None)
    send_home(message.chat.id, message.from_user.id)

@bot.message_handler(commands=["admin"])
def admin_command(message):
    if not is_admin(message.from_user.id):
        return bot.reply_to(message, "Մուտքն արգելված է։")
    bot.send_message(message.chat.id, "👨‍💻 <b>Ադմին վահանակ</b>", reply_markup=admin_menu())

@bot.callback_query_handler(func=lambda c: True)
def callbacks(call):
    uid, cid, mid, data = call.from_user.id, call.message.chat.id, call.message.message_id, call.data
    bot.answer_callback_query(call.id)

    if data == "home":
        user_state.pop(uid, None)
        user_temp.pop(uid, None)
        return send_home(cid, uid, mid)

    if data == "products":
        rows = list_products()
        if not rows:
            return bot.send_message(cid, "Այս պահին ապրանքներ չկան։", reply_markup=back_kb())
        kb = InlineKeyboardMarkup()
        for p in rows:
            kb.add(InlineKeyboardButton(
                f"{p['emoji']} {p['name']}", callback_data=f"product:{p['id']}"
            ))
        kb.add(InlineKeyboardButton("⬅️ Գլխավոր մենյու", callback_data="home"))
        return bot.send_message(cid, "🛍 <b>Ընտրեք ապրանքը</b>", reply_markup=kb)

    if data.startswith("product:"):
        pid = int(data.split(":")[1])
        with db() as con:
            p = con.execute("SELECT * FROM products WHERE id=? AND active=1", (pid,)).fetchone()
        if not p:
            return bot.send_message(cid, "Ապրանքը հասանելի չէ։")
        user_temp[uid] = {"product_id": pid}
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(
            InlineKeyboardButton(f"1E — ${p['price_1e']:.2f}", callback_data="size:1E"),
            InlineKeyboardButton(f"2E — ${p['price_2e']:.2f}", callback_data="size:2E")
        )
        kb.add(InlineKeyboardButton("⬅️ Ապրանքներ", callback_data="products"))
        text = f"{p['emoji']} <b>{p['name']}</b>\n\nԸնտրեք չափը։"
        if p["photo_file_id"]:
            try:
                return bot.send_photo(cid, p["photo_file_id"], caption=text, reply_markup=kb)
            except Exception:
                pass
        return bot.send_message(cid, text, reply_markup=kb)

    if data.startswith("size:"):
        temp = user_temp.get(uid)
        if not temp or "product_id" not in temp:
            return bot.send_message(cid, "Սկսեք նորից՝ /start")
        size = data.split(":")[1]
        with db() as con:
            p = con.execute("SELECT * FROM products WHERE id=?", (temp["product_id"],)).fetchone()
        if not p:
            return bot.send_message(cid, "Ապրանքը չի գտնվել։")
        temp["size"] = size
        temp["price"] = float(p["price_1e"] if size == "1E" else p["price_2e"])
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("📍 Ընտրել տեղանքը", callback_data="choose_region"))
        kb.add(InlineKeyboardButton("❌ Չեղարկել", callback_data="home"))
        return bot.send_message(
            cid, f"Ընտրված է՝ <b>{p['name']}</b>\nՉափ՝ <b>{size}</b>\nԳին՝ <b>${temp['price']:.2f}</b>",
            reply_markup=kb
        )

    if data == "choose_region":
        kb = InlineKeyboardMarkup(row_width=2)
        for region in CITIES:
            kb.add(InlineKeyboardButton(region, callback_data=f"region:{region}"))
        kb.add(InlineKeyboardButton("❌ Չեղարկել", callback_data="home"))
        return bot.send_message(cid, "🏙 Ընտրեք մարզը կամ Երևանը։", reply_markup=kb)

    if data.startswith("region:"):
        region = data.split(":", 1)[1]
        if region not in CITIES:
            return
        user_temp.setdefault(uid, {})["region"] = region
        kb = InlineKeyboardMarkup(row_width=2)
        for city in CITIES[region]:
            kb.add(InlineKeyboardButton(city, callback_data=f"city:{city}"))
        kb.add(InlineKeyboardButton("⬅️ Մարզերի ցանկ", callback_data="choose_region"))
        return bot.send_message(cid, f"📍 Ընտրեք տեղանքը ({region})", reply_markup=kb)

    if data.startswith("city:"):
        temp = user_temp.get(uid, {})
        if "product_id" not in temp or "size" not in temp:
            return bot.send_message(cid, "Սկսեք նորից՝ /start")
        city = data.split(":", 1)[1]
        temp["city"] = city
        with db() as con:
            p = con.execute("SELECT * FROM products WHERE id=?", (temp["product_id"],)).fetchone()
            cur = con.execute("""
                INSERT INTO orders(user_id,product_id,product_name,city,size,price,status,created_at)
                VALUES(?,?,?,?,?,?,?,?)
            """, (uid, p["id"], p["name"], city, temp["size"], temp["price"], "DEMO՝ սպասման մեջ", now()))
            oid = cur.lastrowid
        user_temp.pop(uid, None)
        try:
            bot.send_message(
                ADMIN_ID,
                f"🆕 <b>Նոր DEMO պատվեր #{oid}</b>\n"
                f"Հաճախորդ՝ <code>{uid}</code>\nԱպրանք՝ {p['name']}\n"
                f"Տեղանք՝ {city}\nՉափ՝ {temp['size']}\nԳին՝ ${temp['price']:.2f}"
            )
        except Exception:
            pass
        return bot.send_message(
            cid, f"✅ <b>DEMO պատվերը ստեղծվեց #{oid}</b>\n\n"
                 f"Ապրանք՝ {p['name']}\nՏեղանք՝ {city}\n"
                 f"Չափ՝ {temp['size']}\nԳին՝ ${temp['price']:.2f}\n\n"
                 "Սա փորձնական պատվեր է։ Իրական վճարում չի կատարվել։",
            reply_markup=main_menu(uid)
        )

    if data == "balance":
        with db() as con:
            row = con.execute("SELECT balance FROM users WHERE user_id=?", (uid,)).fetchone()
        balance = float(row["balance"]) if row else 0
        return bot.send_message(
            cid, f"💰 <b>DEMO հաշվեկշիռ</b>\n\n<code>${balance:.2f}</code>\n\n"
                 "Սա միայն փորձնական գումար է, իրական դրամական արժեք չունի։",
            reply_markup=back_kb()
        )

    if data == "topup":
        user_state[uid] = "topup_amount"
        return bot.send_message(
            cid, "➕ Գրեք փորձնական համալրման գումարը USD-ով (օրինակ՝ 25)։\n"
                 "Մի մուտքագրեք քարտի կամ դրամապանակի տվյալներ։",
            reply_markup=back_kb()
        )

    if data == "myorders":
        with db() as con:
            rows = con.execute(
                "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)
            ).fetchall()
        if not rows:
            return bot.send_message(cid, "Դեռ պատվերներ չունեք։", reply_markup=back_kb())
        kb = InlineKeyboardMarkup()
        lines = ["🛒 <b>Իմ պատվերները</b>\n"]
        for o in rows:
            lines.append(
                f"#{o['id']} — {o['product_name']} / {o['size']} / ${o['price']:.2f}\n"
                f"📍 {o['city']} · {o['status']}"
            )
            if o["status"] == "DEMO՝ սպասման մեջ":
                kb.add(InlineKeyboardButton(f"❌ Չեղարկել #{o['id']}", callback_data=f"cancel:{o['id']}"))
        kb.add(InlineKeyboardButton("⬅️ Գլխավոր մենյու", callback_data="home"))
        return bot.send_message(cid, "\n\n".join(lines), reply_markup=kb)

    if data.startswith("cancel:"):
        oid = int(data.split(":")[1])
        with db() as con:
            cur = con.execute(
                "UPDATE orders SET status='Չեղարկված' WHERE id=? AND user_id=? AND status='DEMO՝ սպասման մեջ'",
                (oid, uid)
            )
        if cur.rowcount:
            return bot.send_message(cid, f"❌ DEMO պատվեր #{oid}-ը չեղարկվեց։", reply_markup=main_menu(uid))
        return bot.send_message(cid, "Պատվերը հնարավոր չէ չեղարկել։", reply_markup=main_menu(uid))

    if data == "rate":
        price, source = get_rate()
        if price is None:
            msg = "💎 DASH-ի գինը հիմա հասանելի չէ։ Փորձեք ավելի ուշ։"
        else:
            msg = f"💎 <b>DASH-ի ընթացիկ շուկայական գին</b>\n\n${price:.4f} USD\nԱղբյուր՝ {source}\n\nԳինը տեղեկատվական է, ոչ թե վճարման առաջարկ։"
        return bot.send_message(cid, msg, reply_markup=back_kb())

    if data == "help":
        return bot.send_message(
            cid, "ℹ️ <b>Օգնություն</b>\n\n"
                 "Ապրանք ընտրեք, նշեք չափն ու տեղանքը՝ DEMO պատվեր ստեղծելու համար։\n"
                 "Հաշվեկշիռն ու համալրումները վիրտուալ են։\n"
                 "Ադմինի հետ կապի համար գրեք բոտի պատասխանատուին։",
            reply_markup=back_kb()
        )

    # Admin-only actions
    if data.startswith("adm_") or data == "admin" or data.startswith("approve_topup:") or data.startswith("reject_topup:") or data.startswith("order_status:"):
        if not is_admin(uid):
            return bot.send_message(cid, "Մուտքն արգելված է։")

    if data == "admin":
        return bot.send_message(cid, "👨‍💻 <b>Ադմին վահանակ</b>", reply_markup=admin_menu())

    if data == "adm_orders":
        with db() as con:
            rows = con.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 15").fetchall()
        if not rows:
            return bot.send_message(cid, "Պատվերներ չկան։", reply_markup=admin_menu())
        for o in rows:
            kb = InlineKeyboardMarkup()
            kb.add(
                InlineKeyboardButton("✅ Ավարտված", callback_data=f"order_status:{o['id']}:Ավարտված"),
                InlineKeyboardButton("❌ Չեղարկել", callback_data=f"order_status:{o['id']}:Չեղարկված")
            )
            bot.send_message(cid,
                f"Պատվեր #{o['id']} · <code>{o['user_id']}</code>\n"
                f"{o['product_name']} · {o['size']} · ${o['price']:.2f}\n"
                f"{o['city']} · {o['status']}", reply_markup=kb)
        return

    if data.startswith("order_status:"):
        _, oid, status = data.split(":", 2)
        with db() as con:
            con.execute("UPDATE orders SET status=? WHERE id=?", (status, int(oid)))
        return bot.send_message(cid, f"Պատվեր #{oid}՝ {status}", reply_markup=admin_menu())

    if data == "adm_topups":
        with db() as con:
            rows = con.execute("SELECT * FROM topups WHERE status='Սպասման մեջ' ORDER BY id DESC LIMIT 20").fetchall()
        if not rows:
            return bot.send_message(cid, "Սպասող համալրման հայտեր չկան։", reply_markup=admin_menu())
        for t in rows:
            kb = InlineKeyboardMarkup()
            kb.add(
                InlineKeyboardButton("✅ Հաստատել DEMO", callback_data=f"approve_topup:{t['id']}"),
                InlineKeyboardButton("❌ Մերժել", callback_data=f"reject_topup:{t['id']}")
            )
            bot.send_message(cid,
                f"Հայտ #{t['id']} · օգտատեր <code>{t['user_id']}</code>\nԳումար՝ ${t['amount']:.2f}",
                reply_markup=kb)
        return

    if data.startswith("approve_topup:"):
        tid = int(data.split(":")[1])
        with db() as con:
            t = con.execute("SELECT * FROM topups WHERE id=? AND status='Սպասման մեջ'", (tid,)).fetchone()
            if not t:
                return bot.send_message(cid, "Հայտը չի գտնվել կամ արդեն մշակվել է։")
            con.execute("UPDATE topups SET status='Հաստատված DEMO' WHERE id=?", (tid,))
            con.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (t["amount"], t["user_id"]))
        bot.send_message(t["user_id"], f"✅ Ձեր DEMO հայտը հաստատվեց։ Ավելացվել է ${t['amount']:.2f} փորձնական գումար։")
        return bot.send_message(cid, f"Հայտ #{tid}-ը հաստատվեց DEMO ռեժիմում։", reply_markup=admin_menu())

    if data.startswith("reject_topup:"):
        tid = int(data.split(":")[1])
        with db() as con:
            t = con.execute("SELECT * FROM topups WHERE id=? AND status='Սպասման մեջ'", (tid,)).fetchone()
            if not t:
                return bot.send_message(cid, "Հայտը չի գտնվել կամ արդեն մշակվել է։")
            con.execute("UPDATE topups SET status='Մերժված' WHERE id=?", (tid,))
        bot.send_message(t["user_id"], f"❌ Ձեր DEMO համալրման հայտը #{tid} մերժվել է։")
        return bot.send_message(cid, f"Հայտ #{tid}-ը մերժվեց։", reply_markup=admin_menu())

    if data == "adm_users":
        with db() as con:
            rows = con.execute("SELECT user_id,username,balance FROM users ORDER BY created_at DESC LIMIT 20").fetchall()
        lines = ["👥 <b>Վերջին հաճախորդները</b>"]
        for u in rows:
            lines.append(f"<code>{u['user_id']}</code> @{u['username']} · DEMO ${u['balance']:.2f}")
        return bot.send_message(cid, "\n".join(lines), reply_markup=admin_menu())

    if data == "adm_photos":
        with db() as con:
            rows = con.execute("SELECT id,name,photo_file_id FROM products WHERE active=1").fetchall()
        kb = InlineKeyboardMarkup()
        for p in rows:
            label = "🖼" if p["photo_file_id"] else "➕"
            kb.add(InlineKeyboardButton(f"{label} {p['name']}", callback_data=f"photo_product:{p['id']}"))
        kb.add(InlineKeyboardButton("⬅️ Ադմին մենյու", callback_data="admin"))
        return bot.send_message(cid, "Ընտրեք ապրանքը՝ նկարը ավելացնելու կամ փոխելու համար։", reply_markup=kb)

    if data.startswith("photo_product:"):
        if not is_admin(uid):
            return
        pid = int(data.split(":")[1])
        user_state[uid] = f"photo:{pid}"
        return bot.send_message(cid, "Ուղարկեք ապրանքի նոր նկարը՝ որպես լուսանկար։ Նկարը կփոխարինի հինը։")

    if data == "adm_add_product":
        user_state[uid] = "add_product"
        return bot.send_message(cid, "Ուղարկեք ապրանքի տվյալները այս ձևով՝\nԱնուն | 1E գին | 2E գին | emoji\nՕրինակ՝ Մեղր | 8 | 10 | 🍯")

    if data == "adm_edit_product":
        with db() as con:
            rows = con.execute("SELECT id,name FROM products WHERE active=1").fetchall()
        kb = InlineKeyboardMarkup()
        for p in rows:
            kb.add(InlineKeyboardButton(p["name"], callback_data=f"edit_product:{p['id']}"))
        kb.add(InlineKeyboardButton("⬅️ Ադմին մենյու", callback_data="admin"))
        return bot.send_message(cid, "Ընտրեք ապրանքը՝ փոփոխելու համար։", reply_markup=kb)

    if data.startswith("edit_product:"):
        pid = int(data.split(":")[1])
        user_state[uid] = f"edit_product:{pid}"
        return bot.send_message(cid, "Ուղարկեք նոր տվյալները՝ Անուն | 1E գին | 2E գին | emoji")

    if data == "adm_delete_product":
        with db() as con:
            rows = con.execute("SELECT id,name FROM products WHERE active=1").fetchall()
        kb = InlineKeyboardMarkup()
        for p in rows:
            kb.add(InlineKeyboardButton(f"🗑 {p['name']}", callback_data=f"delete_product:{p['id']}"))
        kb.add(InlineKeyboardButton("⬅️ Ադմին մենյու", callback_data="admin"))
        return bot.send_message(cid, "Ընտրեք ապրանքը՝ ցանկից հեռացնելու համար։", reply_markup=kb)

    if data.startswith("delete_product:"):
        pid = int(data.split(":")[1])
        with db() as con:
            con.execute("UPDATE products SET active=0 WHERE id=?", (pid,))
        return bot.send_message(cid, "Ապրանքը հեռացվեց ցուցակից։", reply_markup=admin_menu())

    if data.startswith("edit_product:"):
        return

@bot.message_handler(content_types=["photo"])
def photo_handler(message):
    uid = message.from_user.id
    state = user_state.get(uid, "")
    if not is_admin(uid) or not state.startswith("photo:"):
        return
    pid = int(state.split(":")[1])
    file_id = message.photo[-1].file_id
    with db() as con:
        con.execute("UPDATE products SET photo_file_id=? WHERE id=?", (file_id, pid))
    user_state.pop(uid, None)
    bot.reply_to(message, "✅ Ապրանքի նկարը պահպանվեց։", reply_markup=admin_menu())

@bot.message_handler(content_types=["text"])
def text_handler(message):
    uid = message.from_user.id
    ensure_user(message)
    state = user_state.get(uid)

    if state == "topup_amount":
        try:
            amount = float(message.text.replace(",", "."))
            if not (1 <= amount <= 10000):
                raise ValueError
        except ValueError:
            return bot.reply_to(message, "Մուտքագրեք 1-ից 10000 միջակայքի գումար, օրինակ՝ 25։")
        with db() as con:
            cur = con.execute(
                "INSERT INTO topups(user_id,amount,status,created_at) VALUES(?,?,?,?)",
                (uid, amount, "Սպասման մեջ", now())
            )
            tid = cur.lastrowid
        user_state.pop(uid, None)
        bot.send_message(ADMIN_ID,
            f"➕ <b>Նոր DEMO համալրման հայտ #{tid}</b>\nՕգտատեր՝ <code>{uid}</code>\nԳումար՝ ${amount:.2f}")
        return bot.reply_to(message,
            f"✅ DEMO հայտ #{tid}-ը ստեղծվեց։ Այն պետք է հաստատի ադմինը։\nԻրական վճարում չի կատարվել։",
            reply_markup=main_menu(uid))

    if is_admin(uid) and state == "add_product":
        try:
            name, p1, p2, emoji = [x.strip() for x in message.text.split("|")]
            p1, p2 = float(p1), float(p2)
            if p1 <= 0 or p2 <= 0 or not name:
                raise ValueError
            with db() as con:
                con.execute("INSERT INTO products(name,price_1e,price_2e,emoji) VALUES(?,?,?,?)",
                            (name, p1, p2, emoji or "📦"))
            user_state.pop(uid, None)
            return bot.reply_to(message, "✅ Ապրանքն ավելացվեց։", reply_markup=admin_menu())
        except Exception:
            return bot.reply_to(message, "Սխալ ձևաչափ։ Օրինակ՝ Մեղր | 8 | 10 | 🍯")

    if is_admin(uid) and state and state.startswith("edit_product:"):
        try:
            pid = int(state.split(":")[1])
            name, p1, p2, emoji = [x.strip() for x in message.text.split("|")]
            p1, p2 = float(p1), float(p2)
            with db() as con:
                con.execute("UPDATE products SET name=?,price_1e=?,price_2e=?,emoji=?,active=1 WHERE id=?",
                            (name, p1, p2, emoji or "📦", pid))
            user_state.pop(uid, None)
            return bot.reply_to(message, "✅ Ապրանքը փոփոխվեց։", reply_markup=admin_menu())
        except Exception:
            return bot.reply_to(message, "Սխալ ձևաչափ։ Օրինակ՝ Լիմոն | 8 | 9 | 🍋")

    if message.text == "/cancel":
        user_state.pop(uid, None)
        user_temp.pop(uid, None)
        return bot.reply_to(message, "Գործողությունը չեղարկվեց։", reply_markup=main_menu(uid))

    return bot.reply_to(message, "Օգտվեք մենյուից կամ գրեք /start։")

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"DASH DEMO BOT is running")
    def log_message(self, *args):
        return

def run_health_server():
    HTTPServer(("0.0.0.0", PORT), HealthHandler).serve_forever()

if __name__ == "__main__":
    init_db()
    threading.Thread(target=run_health_server, daemon=True).start()
    log.info("DASH DEMO bot starting...")
    while True:
        try:
            bot.infinity_polling(timeout=30, long_polling_timeout=25, skip_pending=True)
        except Exception:
            log.exception("Polling failed; retrying in 5 seconds")
            time.sleep(5)
'''

files["requirements.txt"] = """pyTelegramBotAPI==4.29.1
requests==2.32.5
"""

files["render.yaml"] = """services:
  - type: web
    name: dash-demo-bot
    runtime: python
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: python bot.py
    envVars:
      - key: BOT_TOKEN
        sync: false
      - key: ADMIN_ID
        sync: false
      - key: DB_PATH
        value: /var/data/dash_demo.sqlite3
      - key: PYTHON_VERSION
        value: 3.12.8
    disk:
      name: dash-demo-data
      mountPath: /var/data
      sizeGB: 1
"""

files["README.md"] = """# DASH Telegram Bot — DEMO

Այս նախագիծը փորձնական Telegram խանութի բոտ է։

## Կարևոր
- Հաշվեկշիռը վիրտուալ է։
- Համալրումները միայն DEMO հայտեր են։
- Կրիպտո փոխանցումներ, դրամապանակի հասցեներ կամ իրական վճարումներ չկան։
- DASH գինը միայն հանրային շուկայական տվյալ է։

## Տեղադրում
1. Ստեղծեք Telegram բոտ BotFather-ի միջոցով և ստացեք token։
2. GitHub-ում վերբեռնեք նախագծի ֆայլերը։
3. Render-ում ընտրեք **New > Blueprint** և միացրեք repository-ն։
4. Environment Variables-ում լրացրեք՝
   - `BOT_TOKEN` — BotFather-ի token-ը
   - `ADMIN_ID` — ձեր Telegram numeric user ID-ն
5. Deploy արեք։
6. Telegram-ում բացեք բոտը և ուղարկեք `/start`։

## Ադմինի հնարավորություններ
- `/admin` — ադմին վահանակ
- Պատվերների դիտում և կարգավիճակի փոփոխում
- DEMO համալրման հայտերի հաստատում կամ մերժում
- Հաճախորդների ցուցակ
- Ապրանքի ավելացում, փոփոխում, հեռացում
- Ապրանքի լուսանկարի ավելացում/փոխարինում

## Ապրանք ավելացնելու ձևաչափ
`Անուն | 1E գին | 2E գին | emoji`

Օրինակ՝ `Մեղր | 8 | 10 | 🍯`

## Նկար ավելացնել
Ադմին վահանակ > Ապրանքների նկարներ > ընտրել ապրանքը > ուղարկել լուսանկարը։

## Նշում տվյալների պահպանման մասին
Render-ի Persistent Disk-ը պետք է միացված լինի։ `render.yaml`-ում այն սահմանված է `/var/data` հասցեում։
"""

for name, content in files.items():
    with open(os.path.join(base, name), "w", encoding="utf-8") as f:
        f.write(content)

zip_path = "/mnt/data/DASH_DEMO_BOT.zip"
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for name in files:
        z.write(os.path.join(base, name), arcname=f"DASH_DEMO_BOT/{name}")

print("Created:", zip_path)
print("Files:", ", ".join(files.keys()))
