import asyncio
import html
import logging
import os
import sqlite3
import time

import aiohttp
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
    KeyboardButton, Message, ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
DASH_ADDRESS = os.getenv("DASH_ADDRESS", "XdUiuujqEJQ6UkaPTvkkd53mcmVA7FdzAc")
DB_PATH = os.getenv("DB_PATH", "shop.db")
RATE_TTL = 300
COINGECKO_URL = "https://api.coingecko.com/api/v3/simple/price?ids=dash&vs_currencies=usd"

STATUS = {"new": "🕒 Նոր", "done": "✅ Ավարտված", "cancelled": "❌ Չեղարկված"}

logging.basicConfig(level=logging.INFO)
router = Router()

os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS cities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    city_id INTEGER NOT NULL REFERENCES cities(id),
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    name TEXT,
    city_id INTEGER REFERENCES cities(id),
    balance_cents INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(tg_id),
    city_id INTEGER NOT NULL,
    product_name TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    created_at INTEGER NOT NULL
);
""")
db.commit()


# ---------- DB helpers ----------
def fetch(sql, p=()):
    return db.execute(sql, p).fetchall()


def fetch_one(sql, p=()):
    return db.execute(sql, p).fetchone()


def run(sql, p=()):
    cur = db.execute(sql, p)
    db.commit()
    return cur


def ensure_user(tg_user):
    run("INSERT OR IGNORE INTO users (tg_id, name) VALUES (?, ?)", (tg_user.id, tg_user.full_name))


def get_user(uid):
    return fetch_one("SELECT * FROM users WHERE tg_id=?", (uid,))


def is_admin(uid):
    return uid in ADMIN_IDS


def parse_id(args):
    return int(args) if args and args.strip().isdigit() else None


# ---------- Price helpers ----------
_rate = {"value": None, "ts": 0.0}


async def get_dash_usd():
    """DASH-ի գինը USD-ով (CoinGecko), 5 րոպե քեշավորված։"""
    if _rate["value"] and time.time() - _rate["ts"] < RATE_TTL:
        return _rate["value"]
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(COINGECKO_URL) as r:
                data = await r.json()
                rate = float(data["dash"]["usd"])
                _rate.update(value=rate, ts=time.time())
                return rate
    except Exception:
        logging.exception("DASH rate error")
        return _rate["value"]


def fmt_usd(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def dash_value(cents: int, rate) -> str:
    return f"{(cents / 100) / rate:.8f} DASH" if rate else "—"


async def fmt_price(cents: int) -> str:
    rate = await get_dash_usd()
    return f"💵 {fmt_usd(cents)}  ≈  {dash_value(cents, rate)}"


def fmt_signed(cents: int) -> str:
    return f"{'+' if cents >= 0 else '−'}{fmt_usd(abs(cents))}"


# ---------- Keyboards ----------
def menu_kb(uid):
    rows = [
        [KeyboardButton(text="🛍 Ապրանքներ"), KeyboardButton(text="🏙 Քաղաք")],
        [KeyboardButton(text="📦 Պատվերներ"), KeyboardButton(text="💰 Հաշվեկշիռ")],
    ]
    if is_admin(uid):
        rows.append([KeyboardButton(text="⚙️ Ադմին")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def cities_kb(prefix):
    b = InlineKeyboardBuilder()
    for c in fetch("SELECT * FROM cities ORDER BY name"):
        b.button(text=c["name"], callback_data=f"{prefix}:{c['id']}")
    b.adjust(2)
    return b.as_markup()


def admin_kb():
    b = InlineKeyboardBuilder()
    b.button(text="➕ Քաղաք", callback_data="adm:city")
    b.button(text="➕ Ապրանք", callback_data="adm:prod")
    b.button(text="💳 Ավելացնել հաշվեկշիռ", callback_data="adm:bal")
    b.button(text="📋 Պատվերներ", callback_data="adm:orders")
    b.adjust(2)
    return b.as_markup()


# ---------- FSM ----------
class AdminStates(StatesGroup):
    city_name = State()
    prod_city = State()
    prod_name = State()
    prod_price = State()
    bal_user = State()
    bal_amount = State()


# ---------- User handlers ----------
async def ask_city(m: Message):
    if not fetch("SELECT 1 FROM cities LIMIT 1"):
        return await m.answer("Քաղաքներ դեռ ավելացված չեն։")
    await m.answer("🏙 Ընտրեք ձեր քաղաքը՝", reply_markup=cities_kb("city"))


@router.message(CommandStart())
async def start(m: Message):
    ensure_user(m.from_user)
    await m.answer("Բարի գալուստ խանութ! 👋", reply_markup=menu_kb(m.from_user.id))
    if not get_user(m.from_user.id)["city_id"]:
        await ask_city(m)


@router.message(F.text == "🏙 Քաղաք")
async def change_city(m: Message):
    ensure_user(m.from_user)
    await ask_city(m)


@router.callback_query(F.data.startswith("city:"))
async def set_city(cb: CallbackQuery):
    ensure_user(cb.from_user)
    city = fetch_one("SELECT * FROM cities WHERE id=?", (int(cb.data.split(":")[1]),))
    if not city:
        return await cb.answer("Չգտնվեց", show_alert=True)
    run("UPDATE users SET city_id=? WHERE tg_id=?", (city["id"], cb.from_user.id))
    await cb.message.edit_text(f"✅ Ընտրված քաղաքը՝ {html.escape(city['name'])}")
    await cb.answer()


@router.message(F.text == "🛍 Ապրանքներ")
async def products(m: Message):
    ensure_user(m.from_user)
    user = get_user(m.from_user.id)
    if not user["city_id"]:
        return await ask_city(m)
    items = fetch("SELECT * FROM products WHERE city_id=? ORDER BY name", (user["city_id"],))
    if not items:
        return await m.answer("Այս քաղաքում ապրանքներ չկան։")
    b = InlineKeyboardBuilder()
    for p in items:
        b.button(text=f"{p['name']} — {fmt_usd(p['price_cents'])}", callback_data=f"prod:{p['id']}")
    b.adjust(1)
    await m.answer("🛍 Ապրանքների ցանկ՝", reply_markup=b.as_markup())


@router.callback_query(F.data.startswith("prod:"))
async def product_view(cb: CallbackQuery):
    p = fetch_one("SELECT * FROM products WHERE id=?", (int(cb.data.split(":")[1]),))
    if not p:
        return await cb.answer("Չգտնվեց", show_alert=True)
    price_line = await fmt_price(p["price_cents"])
    text = f"📦 <b>{html.escape(p['name'])}</b>\n{price_line}"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛒 Գնել", callback_data=f"buy:{p['id']}")]
    ])
    await cb.message.answer(text, reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data.startswith("buy:"))
async def buy(cb: CallbackQuery):
    ensure_user(cb.from_user)
    uid = cb.from_user.id
    p = fetch_one("SELECT * FROM products WHERE id=?", (int(cb.data.split(":")[1]),))
    if not p:
        return await cb.answer("Ապրանքը չի գտնվել", show_alert=True)

    price = p["price_cents"]
    cur = run(
        "UPDATE users SET balance_cents = balance_cents - ? WHERE tg_id=? AND balance_cents >= ?",
        (price, uid, price),
    )
    if cur.rowcount == 0:
        user = get_user(uid)
        rate = await get_dash_usd()
        missing = price - user["balance_cents"]
        await cb.message.answer(
            "❌ Անբավարար հաշվեկշիռ։\n"
            f"Ապրանքի արժեքը՝ {fmt_usd(price)} ≈ {dash_value(price, rate)}\n"
            f"Ձեր հաշվեկշիռը՝ {fmt_usd(user['balance_cents'])}\n"
            f"Պակասում է՝ {fmt_usd(missing)}\n\n"
            "Վճարեք DASH-ով հետևյալ հասցեին՝\n"
            f"<code>{DASH_ADDRESS}</code>\n"
            "Վճարումից հետո ադմինը կհաստատի և կավելացնի հաշվեկշիռը։"
        )
        return await cb.answer()

    order_id = run(
        "INSERT INTO orders (user_id, city_id, product_name, price_cents, status, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (uid, p["city_id"], p["name"], price, "new", int(time.time())),
    ).lastrowid
    new_bal = get_user(uid)["balance_cents"]

    await cb.message.answer(
        f"✅ Պատվերը ընդունված է՝ #{order_id}\n"
        f"📦 {html.escape(p['name'])}\n"
        f"Վճարված՝ {fmt_usd(price)}\n"
        f"Նոր հաշվեկշիռ՝ {fmt_usd(new_bal)}"
    )
    for aid in ADMIN_IDS:
        try:
            await cb.bot.send_message(
                aid,
                f"🆕 Նոր պատվեր #{order_id}\n"
                f"👤 {html.escape(cb.from_user.full_name)} ({uid})\n"
                f"📦 {html.escape(p['name'])} — {fmt_usd(price)}",
            )
        except Exception:
            logging.warning("Admin notify failed: %s", aid)
    await cb.answer()


@router.message(F.text == "📦 Պատվերներ")
async def my_orders(m: Message):
    rows = fetch("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (m.from_user.id,))
    if not rows:
        return await m.answer("Դեռ պատվերներ չունեք։")
    lines = [
        f"#{r['id']} • {html.escape(r['product_name'])} • {fmt_usd(r['price_cents'])} • {STATUS[r['status']]}"
        for r in rows
    ]
    await m.answer("📦 Ձեր վերջին պատվերները՝\n" + "\n".join(lines))


@router.message(F.text == "💰 Հաշվեկշիռ")
async def balance(m: Message):
    ensure_user(m.from_user)
    user = get_user(m.from_user.id)
    rate = await get_dash_usd()
    await m.answer(
        f"💰 Ձեր հաշվեկշիռը՝ {fmt_usd(user['balance_cents'])} ≈ {dash_value(user['balance_cents'], rate)}\n\n"
        "Լրացնելու համար վճարեք DASH-ով՝\n"
        f"<code>{DASH_ADDRESS}</code>\n"
        "Ադմինը կհաստատի և կավելացնի գումարը։\n\n"
        f"Ձեր ID՝ <code>{m.from_user.id}</code>"
    )


# ---------- Admin: panel ----------
@router.message(F.text == "⚙️ Ադմին", F.from_user.id.in_(ADMIN_IDS))
async def admin_panel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(
        "⚙️ Ադմին վահանակ\n\n"
        "Հրամաններ՝\n"
        "/done ID — պատվերն ավարտել\n"
        "/cancel_order ID — չեղարկել և վերադարձնել գումարը\n"
        "/cancel — ընթացիկ գործողության չեղարկում",
        reply_markup=admin_kb(),
    )


@router.message(Command("cancel"))
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Գործողությունը չեղարկված է ❌", reply_markup=menu_kb(m.from_user.id))


# Add city
@router.callback_query(F.data == "adm:city", F.from_user.id.in_(ADMIN_IDS))
async def adm_city(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.city_name)
    await cb.message.answer("Մուտքագրեք քաղաքի անունը՝")
    await cb.answer()


@router.message(AdminStates.city_name, F.from_user.id.in_(ADMIN_IDS))
async def save_city(m: Message, state: FSMContext):
    name = m.text.strip()
    try:
        run("INSERT INTO cities (name) VALUES (?)", (name,))
    except sqlite3.IntegrityError:
        return await m.answer("Այդ քաղաքն արդեն կա։")
    await state.clear()
    await m.answer(f"✅ Քաղաքը ավելացվեց՝ {html.escape(name)}")


# Add product
@router.callback_query(F.data == "adm:prod", F.from_user.id.in_(ADMIN_IDS))
async def adm_prod(cb: CallbackQuery, state: FSMContext):
    if not fetch("SELECT 1 FROM cities LIMIT 1"):
        return await cb.answer("Նախ ավելացրեք քաղաք", show_alert=True)
    await state.set_state(AdminStates.prod_city)
    await cb.message.answer("Ընտրեք քաղաքը ապրանքի համար՝", reply_markup=cities_kb("pc"))
    await cb.answer()


@router.callback_query(AdminStates.prod_city, F.data.startswith("pc:"), F.from_user.id.in_(ADMIN_IDS))
async def prod_city(cb: CallbackQuery, state: FSMContext):
    await state.update_data(city_id=int(cb.data.split(":")[1]))
    await state.set_state(AdminStates.prod_name)
    await cb.message.answer("Մուտքագրեք ապրանքի անունը՝")
    await cb.answer()


@router.message(AdminStates.prod_name, F.from_user.id.in_(ADMIN_IDS))
async def prod_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text.strip())
    await state.set_state(AdminStates.prod_price)
    await m.answer("Մուտքագրեք գինը USD-ով (օր․ 12.50)՝")


@router.message(AdminStates.prod_price, F.from_user.id.in_(ADMIN_IDS))
async def prod_price(m: Message, state: FSMContext):
    try:
        cents = round(float(m.text.replace(",", ".")) * 100)
        if cents <= 0:
            raise ValueError
    except ValueError:
        return await m.answer("Անվավեր գին, փորձեք կրկին։")
    data = await state.get_data()
    run(
        "INSERT INTO products (city_id, name, price_cents) VALUES (?,?,?)",
        (data["city_id"], data["name"], cents),
    )
    await state.clear()
    await m.answer(f"✅ Ապրանքը ավելացվեց՝ {html.escape(data['name'])} — {fmt_usd(cents)}")


# Add balance
@router.callback_query(F.data == "adm:bal", F.from_user.id.in_(ADMIN_IDS))
async def adm_bal(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.bal_user)
    await cb.message.answer("Մուտքագրեք օգտատիրոջ Telegram ID-ն՝")
    await cb.answer()


@router.message(AdminStates.bal_user, F.from_user.id.in_(ADMIN_IDS))
async def bal_user(m: Message, state: FSMContext):
    if not m.text.strip().isdigit():
        return await m.answer("Անվավեր ID, փորձեք կրկին։")
    uid = int(m.text.strip())
    if not get_user(uid):
        return await m.answer("Օգտատերը չի գտնվել (թող գրի /start)։")
    await state.update_data(uid=uid)
    await state.set_state(AdminStates.bal_amount)
    await m.answer("Մուտքագրեք գումարը USD-ով (բացասական՝ հանելու համար)՝")


@router.message(AdminStates.bal_amount, F.from_user.id.in_(ADMIN_IDS))
async def bal_amount(m: Message, state: FSMContext):
    try:
        cents = round(float(m.text.replace(",", ".")) * 100)
    except ValueError:
        return await m.answer("Անվավեր գումար, փորձեք կրկին։")
    data = await state.get_data()
    uid = data["uid"]
    run("UPDATE users SET balance_cents = balance_cents + ? WHERE tg_id=?", (cents, uid))
    new_bal = get_user(uid)["balance_cents"]
    await state.clear()
    await m.answer(f"✅ Թարմացվեց։ Նոր հաշվեկշիռ՝ {fmt_usd(new_bal)}")
    try:
        await m.bot.send_message(
            uid,
            f"💳 Ձեր հաշվեկշիռը թարմացվեց՝ {fmt_signed(cents)}\n"
            f"Նոր հաշվեկշիռ՝ {fmt_usd(new_bal)}",
        )
    except Exception:
        logging.warning("User notify failed: %s", uid)


# Orders list
@router.callback_query(F.data == "adm:orders", F.from_user.id.in_(ADMIN_IDS))
async def adm_orders(cb: CallbackQuery):
    rows = fetch(
        "SELECT o.*, u.name AS uname FROM orders o JOIN users u ON u.tg_id = o.user_id "
        "ORDER BY o.id DESC LIMIT 20"
    )
    if not rows:
        await cb.message.answer("Պատվերներ չկան։")
    else:
        lines = [
            f"#{r['id']} | {html.escape(r['uname'] or '')} | {html.escape(r['product_name'])} | "
            f"{fmt_usd(r['price_cents'])} | {STATUS[r['status']]}"
            for r in rows
        ]
        await cb.message.answer("📋 Վերջին պատվերները՝\n" + "\n".join(lines))
    await cb.answer()


@router.message(Command("done"), F.from_user.id.in_(ADMIN_IDS))
async def done(m: Message, command: CommandObject):
    oid = parse_id(command.args)
    if not oid:
        return await m.answer("Օգտագործում՝ /done ID")
    cur = run("UPDATE orders SET status='done' WHERE id=? AND status='new'", (oid,))
    if not cur.rowcount:
        return await m.answer("Պատվերը չի գտնվել կամ արդեն փոփոխված է։")
    o = fetch_one("SELECT * FROM orders WHERE id=?", (oid,))
    await m.answer(f"✅ Պատվեր #{oid} ավարտված է")
    try:
        await m.bot.send_message(o["user_id"], f"✅ Ձեր պատվեր #{oid}-ը ավարտված է։")
    except Exception:
        logging.warning("User notify failed")


@router.message(Command("cancel_order"), F.from_user.id.in_(ADMIN_IDS))
async def cancel_order(m: Message, command: CommandObject):
    oid = parse_id(command.args)
    if not oid:
        return await m.answer("Օգտագործում՝ /cancel_order ID")
    o = fetch_one("SELECT * FROM orders WHERE id=? AND status='new'", (oid,))
    if not o:
        return await m.answer("Պատվերը չի գտնվել կամ արդեն փոփոխված է։")
    run("UPDATE orders SET status='cancelled' WHERE id=?", (oid,))
    run("UPDATE users SET balance_cents = balance_cents + ? WHERE tg_id=?", (o["price_cents"], o["user_id"]))
    await m.answer(f"❌ Պատվեր #{oid} չեղարկված է, գումարը վերադարձված է։")
    try:
        await m.bot.send_message(
            o["user_id"],
            f"❌ Ձեր պատվեր #{oid}-ը չեղարկվել է, {fmt_usd(o['price_cents'])} գումարը վերադարձվել է հաշվեկշիռ։",
        )
    except Exception:
        logging.warning("User notify failed")


# ---------- Run ----------
async def main():
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN պետք է սահմանել")
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
    # ---------- RENDER HEALTH CHECK ----------

async def health_check(request):
    return web.json_response({
        "status": "online",
        "bot": "running"
    })


async def start_health_server():
    app = web.Application()

    app.router.add_get("/", health_check)
    app.router.add_get("/health", health_check)

    runner = web.AppRunner(app)
    await runner.setup()

    port = int(os.getenv("PORT", "10000"))

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        port
    )

    await site.start()

    logging.info("Health server started on port %s", port)

    return runner
