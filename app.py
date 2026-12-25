
import os
import re
import time
import html
import sqlite3
import threading
import requests
import telebot

from flask import Flask, request
from datetime import datetime
from zoneinfo import ZoneInfo

# ==================================================
# 1. ԿԱՐԳԱՎՈՐՈՒՄՆԵՐ
# ==================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
PIN_CODE = os.getenv("PIN_CODE", "0101")
COINGECKO_API_KEY = os.getenv("COINGECKO_API_KEY", "")

DATABASE = os.getenv("DATABASE_PATH", "dash_database.db")

MIN_CONFIRMATIONS = 1
CHECK_INTERVAL = 30
HISTORY_LIMIT = 10

INSIGHT_API = "https://insight.dash.org/insight-api"
PRICE_API = "https://api.coingecko.com/api/v3/simple/price"
BINANCE_API = "https://api.binance.com/api/v3/ticker/price"

if not BOT_TOKEN or not WEBHOOK_URL:
    raise ValueError("Սահմանեք BOT_TOKEN և WEBHOOK_URL")

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

session = requests.Session()

pending_pin = set()

monitor_started = False
monitor_lock = threading.Lock()
receipt_lock = threading.Lock()

# USD գնի պահոց
price_cache = {
    "price": None,
    "updated": 0
}

price_lock = threading.Lock()


# ==================================================
# 2. ՏՎՅԱԼՆԵՐԻ ԲԱԶԱ
# ==================================================

def database():
    return sqlite3.connect(DATABASE, timeout=30)


def init_database():

    with database() as con:

        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                chat_id INTEGER PRIMARY KEY,
                authorized INTEGER DEFAULT 0
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS addresses (
                chat_id INTEGER NOT NULL,
                address TEXT NOT NULL,
                PRIMARY KEY(chat_id, address)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS receipts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                address TEXT NOT NULL,
                txid TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                UNIQUE(address, txid)
            )
        """)


init_database()


def is_authorized(chat_id):

    with database() as con:

        result = con.execute(
            "SELECT authorized FROM users WHERE chat_id=?",
            (chat_id,)
        ).fetchone()

    return bool(result and result[0] == 1)


def authorize_user(chat_id):

    with database() as con:

        con.execute("""
            INSERT INTO users(chat_id, authorized)
            VALUES (?, 1)
            ON CONFLICT(chat_id)
            DO UPDATE SET authorized=1
        """, (chat_id,))


# ==================================================
# 3. DASH API
# ==================================================

def api_get(endpoint, params=None):

    try:

        response = session.get(
            f"{INSIGHT_API}/{endpoint.lstrip('/')}",
            params=params,
            timeout=20
        )

        response.raise_for_status()

        return response.json()

    except Exception as error:

        print("DASH API ERROR:", repr(error))

        return None


# ==================================================
# 4. DASH ՀԱՍՑԵԻ ՍՏՈՒԳՈՒՄ
# ==================================================

def valid_address(address):

    return bool(
        re.fullmatch(
            r"[X7][1-9A-HJ-NP-Za-km-z]{33}",
            address
        )
    )


def verify_address(address):

    data = api_get(
        f"addr/{address}",
        {"noTxList": 1}
    )

    return (
        isinstance(data, dict)
        and data.get("addrStr") == address
    )


# ==================================================
# 5. DASH USD ԳԻՆ
# ==================================================

def get_dash_price():

    with price_lock:

        # Օգտագործում ենք վերջին գինը 60 վայրկյան
        if (
            price_cache["price"] is not None
            and time.time() - price_cache["updated"] < 60
        ):

            return price_cache["price"]

        # ԱՂԲՅՈՒՐ 1 — COINGECKO

        try:

            headers = {}

            if COINGECKO_API_KEY:

                headers["x-cg-demo-api-key"] = COINGECKO_API_KEY

            response = session.get(
                PRICE_API,
                params={
                    "ids": "dash",
                    "vs_currencies": "usd"
                },
                headers=headers,
                timeout=15
            )

            response.raise_for_status()

            data = response.json()

            price = float(data["dash"]["usd"])

            if price > 0:

                price_cache["price"] = price
                price_cache["updated"] = time.time()

                print("DASH PRICE COINGECKO:", price)

                return price

        except Exception as error:

            print("COINGECKO ERROR:", repr(error))

        # ԱՂԲՅՈՒՐ 2 — BINANCE

        try:

            response = session.get(
                BINANCE_API,
                params={
                    "symbol": "DASHUSDT"
                },
                timeout=15
            )

            response.raise_for_status()

            data = response.json()

            price = float(data["price"])

            if price > 0:

                price_cache["price"] = price
                price_cache["updated"] = time.time()

                print("DASH PRICE BINANCE:", price)

                return price

        except Exception as error:

            print("BINANCE ERROR:", repr(error))

        # Եթե երկու API-ն էլ չեն աշխատում,
        # օգտագործում ենք վերջին պահպանված գինը։

        if price_cache["price"] is not None:

            print("USING LAST SAVED DASH PRICE")

            return price_cache["price"]

        print("NO DASH USD PRICE AVAILABLE")

        return None


# ==================================================
# 6. ԳՈՐԾԱՐՔՆԵՐ
# ==================================================

def get_transactions(address):

    data = api_get(
        "txs/",
        {"address": address}
    )

    if not isinstance(data, dict):
        return None

    transactions = data.get("txs")

    if isinstance(transactions, list):
        return transactions

    return None


def get_transaction(txid):

    data = api_get(f"tx/{txid}")

    if isinstance(data, dict):
        return data

    return None


# ==================================================
# 7. ՀԱՅԱՍՏԱՆԻ ԺԱՄ
# ==================================================

def get_transaction_time(tx):

    timestamp = tx.get("blocktime") or tx.get("time")

    if not timestamp:
        return "Ամսաթիվը հասանելի չէ"

    try:

        timestamp = int(timestamp)

        # Եթե ժամանակը միլիվայրկյաններով է
        if timestamp > 1000000000000:
            timestamp //= 1000

        yerevan_time = datetime.fromtimestamp(
            timestamp,
            tz=ZoneInfo("Asia/Yerevan")
        )

        return yerevan_time.strftime(
            "%d.%m.%Y | %H:%M:%S"
        )

    except Exception as error:

        print("TIME ERROR:", repr(error))

        return "Ամսաթիվը հասանելի չէ"


# ==================================================
# 8. ԳՈՐԾԱՐՔԻ ՏՎՅԱԼՆԵՐ
# ==================================================

def transaction_info(tx, address):

    amount = 0.0

    for output in tx.get("vout", []):

        script = output.get("scriptPubKey", {})

        addresses = script.get("addresses", [])

        if isinstance(addresses, str):
            addresses = [addresses]

        if script.get("address"):
            addresses.append(script["address"])

        if address in addresses:

            try:
                amount += float(output.get("value", 0))
            except (ValueError, TypeError):
                continue

    if amount <= 0:
        return None

    senders = []

    for vin in tx.get("vin", []):

        sender = vin.get("addr")

        if not sender:

            sender_addresses = vin.get("addresses", [])

            if sender_addresses:
                sender = sender_addresses[0]

        if sender and sender not in senders:
            senders.append(sender)

    sender_text = (
        ", ".join(senders)
        if senders else "Անհայտ"
    )

    return {

        "amount": amount,

        "sender": sender_text,

        "confirmations": int(
            tx.get("confirmations", 0)
        ),

        "time": get_transaction_time(tx),

        "txid": tx.get("txid")

    }


# ==================================================
# 9. ՀԱՍՑԵԻ ԳՐԱՆՑՈՒՄ
# ==================================================

def register_address(chat_id, address):

    transactions = get_transactions(address)

    if transactions is None:

        raise RuntimeError(
            "Հնարավոր չէ ստանալ գործարքների պատմությունը"
        )

    with database() as con:

        cursor = con.execute("""
            INSERT OR IGNORE INTO addresses
            (chat_id, address)
            VALUES (?, ?)
        """, (chat_id, address))

        return cursor.rowcount == 1


# ==================================================
# 10. ՀԱՍՑԵՆԵՐԻ ՑԱՆԿ
# ==================================================

def get_addresses():

    with database() as con:

        return con.execute("""
            SELECT chat_id, address
            FROM addresses
        """).fetchall()


# ==================================================
# 11. ՉԵԿԻ ՍՏԵՂԾՈՒՄ
# ==================================================

def create_receipt(address, txid):

    with database() as con:

        cursor = con.execute("""
            INSERT OR IGNORE INTO receipts
            (address, txid, status)
            VALUES (?, ?, 'pending')
        """, (address, txid))

        if cursor.rowcount == 0:
            return None

        return cursor.lastrowid


def get_or_create_receipt(address, txid):

    with database() as con:

        con.execute("""
            INSERT OR IGNORE INTO receipts
            (address, txid, status)
            VALUES (?, ?, 'pending')
        """, (address, txid))

        result = con.execute("""
            SELECT id
            FROM receipts
            WHERE address=? AND txid=?
        """, (address, txid)).fetchone()

        return result[0] if result else None


def mark_receipt_sent(receipt_id):

    with database() as con:

        con.execute("""
            UPDATE receipts
            SET status='sent'
            WHERE id=?
        """, (receipt_id,))


# ==================================================
# 12. ԳԵՂԵՑԻԿ ՀԱՅԵՐԵՆ ՉԵԿ
# ==================================================

def send_receipt(chat_id, address, info, receipt_id):

    price = get_dash_price()

    if price is not None:

        usd = info["amount"] * price

        usd_text = f"${usd:,.2f}"

    else:

        usd_text = "Գինը ժամանակավորապես անհասանելի է"

    message = (

        "💎 <b>DASH ՎՃԱՐՈՒՄՆԵՐԻ ՀԱՄԱԿԱՐԳ</b>\n"

        "━━━━━━━━━━━━━━━━━━\n"

        f"📬 <b>ՉԵԿ №{receipt_id}</b>\n\n"

        "🟢 <b>ՆՈՐ ՄՈՒՏՔԱՅԻՆ ՓՈԽԱՆՑՈՒՄ</b>\n"

        "━━━━━━━━━━━━━━━━━━\n\n"

        "💰 <b>ՍՏԱՑՎԱԾ ԳՈՒՄԱՐ</b>\n"

        f"<code>{info['amount']:.8f} DASH</code>\n"

        f"💵 <b>Արժեքը դոլարով՝</b> {usd_text}\n\n"

        "━━━━━━━━━━━━━━━━━━\n"

        "📥 <b>ՍՏԱՑՈՂԻ ՀԱՍՑԵ</b>\n"

        f"<code>{html.escape(address)}</code>\n\n"

        "💸 <b>ՈՒՂԱՐԿՈՂԻ ՀԱՍՑԵ</b>\n"

        f"<code>{html.escape(info['sender'])}</code>\n\n"

        "━━━━━━━━━━━━━━━━━━\n"

        "🕒 <b>ՓՈԽԱՆՑՄԱՆ ԱՄՍԱԹԻՎ</b>\n"

        f"{info['time']}\n\n"

        "🔗 <b>ԳՈՐԾԱՐՔԻ ՀԱՄԱՐ (TXID)</b>\n"

        f"<code>{html.escape(info['txid'] or '')}</code>\n\n"

        "━━━━━━━━━━━━━━━━━━\n"

        "✅ <b>ՓՈԽԱՆՑՈՒՄԸ ՀԱՍՏԱՏՎԱԾ Է</b>\n\n"

        "💎 <b>DASH DEPOSIT SYSTEM</b>"

    )

    bot.send_message(
        chat_id,
        message,
        parse_mode="HTML"
    )


# ==================================================
# 13. ՎԵՐՋԻՆ 10 ՀԻՆ ՉԵԿԵՐ
# ==================================================

def send_last_10_receipts(chat_id, address):

    transactions = get_transactions(address)

    if transactions is None:

        bot.send_message(
            chat_id,
            "⚠️ Չհաջողվեց ստանալ փոխանցումների պատմությունը։"
        )

        return

    if not transactions:

        bot.send_message(
            chat_id,
            "📭 Այս հասցեում հին փոխանցումներ չեն գտնվել։"
        )

        return

    # Դասավորում ենք ըստ գործարքի ժամանակի

    def timestamp_of(tx):

        try:
            return int(tx.get("blocktime") or tx.get("time") or 0)
        except (ValueError, TypeError):
            return 0

    transactions = sorted(
        transactions,
        key=timestamp_of,
        reverse=True
    )

    # Վերջին 10-ը՝ հինից նոր

    last_10 = list(
        reversed(transactions[:HISTORY_LIMIT])
    )

    bot.send_message(
        chat_id,

        "📚 <b>ՎԵՐՋԻՆ 10 ՓՈԽԱՆՑՈՒՄՆԵՐԻ ՊԱՏՄՈՒԹՅՈՒՆ</b>\n\n"
        "⏳ Պատրաստում ենք Ձեր չեկերը...",

        parse_mode="HTML"
    )

    sent_count = 0

    for item in last_10:

        txid = item.get("txid")

        if not txid:
            continue

        try:

            tx = get_transaction(txid)

            if not tx:
                continue

            info = transaction_info(tx, address)

            if not info:
                continue

            if info["confirmations"] < MIN_CONFIRMATIONS:
                continue

            receipt_id = get_or_create_receipt(
                address,
                txid
            )

            if receipt_id is None:
                continue

            try:

                with receipt_lock:

                    send_receipt(
                        chat_id,
                        address,
                        info,
                        receipt_id
                    )

                    mark_receipt_sent(receipt_id)

                sent_count += 1

                time.sleep(0.5)

            except Exception as error:

                print("HISTORY SEND ERROR:", repr(error))

        except Exception as error:

            print("HISTORY TRANSACTION ERROR:", repr(error))

    bot.send_message(
        chat_id,

        "━━━━━━━━━━━━━━━━━━\n"

        "✅ <b>ՊԱՏՄՈՒԹՅԱՆ ՈՒՂԱՐԿՈՒՄՆ ԱՎԱՐՏՎԵՑ</b>\n\n"

        f"📬 Հաջողությամբ ուղարկված չեկեր՝ <b>{sent_count}</b>\n\n"

        "💎 DASH DEPOSIT SYSTEM",

        parse_mode="HTML"
    )


# ==================================================
# 14. ՉՈՒՂԱՐԿՎԱԾ ՉԵԿԵՐԻ ԿՐԿՆՈՒՄ
# ==================================================

def retry_pending_receipts():

    with database() as con:

        pending = con.execute("""
            SELECT id, address
            FROM receipts
            WHERE status='pending'
        """).fetchall()

    for receipt_id, address in pending:

        with database() as con:

            owner = con.execute("""
                SELECT chat_id
                FROM addresses
                WHERE address=?
                LIMIT 1
            """, (address,)).fetchone()

            receipt = con.execute("""
                SELECT txid
                FROM receipts
                WHERE id=?
            """, (receipt_id,)).fetchone()

        if not owner or not receipt:
            continue

        chat_id = owner[0]
        txid = receipt[0]

        tx = get_transaction(txid)

        if not tx:
            continue

        info = transaction_info(tx, address)

        if not info:
            continue

        if info["confirmations"] < MIN_CONFIRMATIONS:
            continue

        try:

            with receipt_lock:

                send_receipt(
                    chat_id,
                    address,
                    info,
                    receipt_id
                )

                mark_receipt_sent(receipt_id)

        except Exception as error:

            print("PENDING RECEIPT ERROR:", repr(error))


# ==================================================
# 15. ԱՎՏՈՄԱՏ ՀԵՏԵՎՈՒՄ
# ==================================================

def monitor():

    print("DASH MONITOR STARTED")

    while True:

        try:

            retry_pending_receipts()

            subscriptions = get_addresses()

            for chat_id, address in subscriptions:

                transactions = get_transactions(address)

                if transactions is None:
                    continue

                for item in transactions:

                    txid = item.get("txid")

                    if not txid:
                        continue

                    confirmations = int(
                        item.get("confirmations", 0)
                    )

                    if confirmations < MIN_CONFIRMATIONS:
                        continue

                    tx = get_transaction(txid)

                    if not tx:
                        continue

                    info = transaction_info(tx, address)

                    if not info:
                        continue

                    if info["confirmations"] < MIN_CONFIRMATIONS:
                        continue

                    receipt_id = create_receipt(
                        address,
                        txid
                    )

                    if receipt_id is None:
                        continue

                    try:

                        with receipt_lock:

                            send_receipt(
                                chat_id,
                                address,
                                info,
                                receipt_id
                            )

                            mark_receipt_sent(receipt_id)

                        print(
                            f"Նոր չեկ ուղարկվեց: #{receipt_id}"
                        )

                    except Exception as error:

                        print(
                            "TELEGRAM SEND ERROR:",
                            repr(error)
                        )

        except Exception as error:

            print("MONITOR ERROR:", repr(error))

        time.sleep(CHECK_INTERVAL)


# ==================================================
# 16. TELEGRAM /START
# ==================================================

@bot.message_handler(commands=["start"])
def start_cmd(message):

    user_id = message.from_user.id

    pending_pin.add(user_id)

    bot.send_message(

        message.chat.id,

        "💎 <b>ԲԱՐԻ ԳԱԼՈՒՍՏ DASH ՀԱՄԱԿԱՐԳ</b>\n\n"

        "Բարև Ձեզ 👋\n\n"

        "🔐 Շարունակելու համար խնդրում ենք "
        "մուտքագրել PIN կոդը։\n\n"

        "━━━━━━━━━━━━━━━━━━\n"

        "🔑 <b>Մուտքի հաստատում</b>",

        parse_mode="HTML"
    )


# ==================================================
# 17. TELEGRAM /STOP
# ==================================================

@bot.message_handler(commands=["stop"])
def stop_cmd(message):

    user_id = message.chat.id

    pending_pin.discard(user_id)

    with database() as con:

        con.execute("""
            DELETE FROM addresses
            WHERE chat_id=?
        """, (user_id,))

        con.execute("""
            UPDATE users
            SET authorized=0
            WHERE chat_id=?
        """, (user_id,))

    bot.send_message(

        user_id,

        "⛔ <b>ՀԵՏԵՎՈՒՄԸ ԴԱԴԱՐԵՑՎԱԾ Է</b>\n\n"

        "Ձեր հասցեների վերահսկումը դադարեցվել է։\n\n"

        "Նորից սկսելու համար սեղմեք /start։",

        parse_mode="HTML"
    )


# ==================================================
# 18. ՎԵՐՋԻՆ 10 ՉԵԿԵՐԻ ՀՐԱՄԱՆ
# ==================================================

@bot.message_handler(commands=["history"])
def history_cmd(message):

    user_id = message.from_user.id

    if not is_authorized(user_id):

        bot.send_message(
            message.chat.id,
            "🔐 Նախ մուտք գործեք /start հրամանով։"
        )

        return

    with database() as con:

        addresses = con.execute("""
            SELECT address
            FROM addresses
            WHERE chat_id=?
        """, (user_id,)).fetchall()

    if not addresses:

        bot.send_message(
            message.chat.id,
            "📭 Գրանցված DASH հասցե չկա։"
        )

        return

    for row in addresses:

        send_last_10_receipts(
            user_id,
            row[0]
        )


# ==================================================
# 19. TELEGRAM ՏԵՔՍՏԱՅԻՆ ՀԱՂՈՐԴԱԳՐՈՒԹՅՈՒՆՆԵՐ
# ==================================================

@bot.message_handler(
    content_types=["text"],
    func=lambda message: True
)
def handle_text(message):

    user_id = message.from_user.id
    text = message.text.strip()

    # PIN

    if user_id in pending_pin:

        if text == PIN_CODE:

            pending_pin.discard(user_id)

            authorize_user(user_id)

            bot.send_message(
                message.chat.id,

                "✅ <b>PIN ԿՈԴԸ ՃԻՇՏ Է</b>\n\n"

                "Մուտքը հաջողությամբ հաստատվեց։\n\n"

                "📥 Այժմ ուղարկեք Ձեր DASH դրամապանակի հասցեն։",

                parse_mode="HTML"
            )

        else:

            bot.send_message(
                message.chat.id,

                "❌ <b>ՍԽԱԼ PIN ԿՈԴ</b>\n\n"

                "Խնդրում ենք կրկին փորձել։",

                parse_mode="HTML"
            )

        return

    # Թույլտվություն

    if not is_authorized(user_id):

        bot.send_message(
            message.chat.id,
            "🔐 Մուտք գործելու համար սեղմեք /start։"
        )

        return

    # DASH հասցե

    address = text

    if not valid_address(address):

        bot.send_message(
            message.chat.id,

            "❌ <b>ՀԱՍՑԵՆ ՍԽԱԼ Է</b>\n\n"

            "Ուղարկեք ճիշտ DASH դրամապանակի հասցեն։",

            parse_mode="HTML"
        )

        return

    bot.send_message(
        message.chat.id,
        "⏳ Ստուգում ենք Ձեր DASH հասցեն..."
    )

    if not verify_address(address):

        bot.send_message(
            message.chat.id,

            "❌ Հասցեն չի հաստատվել։\n\n"

            "Փորձեք կրկին կամ ստուգեք հասցեի ճիշտ լինելը։"
        )

        return

    try:

        is_new_address = register_address(
            user_id,
            address
        )

        bot.send_message(
            message.chat.id,

            "💎 <b>ՀԱՍՑԵՆ ՀԱՋՈՂՈՒԹՅԱՄԲ ԸՆԴՈՒՆՎԵԼ Է</b>\n\n"

            "━━━━━━━━━━━━━━━━━━\n"

            "📥 <b>Ձեր DASH հասցեն</b>\n"

            f"<code>{html.escape(address)}</code>\n\n"

            "━━━━━━━━━━━━━━━━━━\n"

            "🟢 <b>ՀԵՏԵՎՈՒՄԸ ՄԻԱՑՎԱԾ Է</b>\n\n"

            "📚 Վերջին 10 փոխանցումների պատմությունը հասանելի է։\n\n"

            "📬 Նոր հաստատված փոխանցումների դեպքում "
            "կստանաք էլեկտրոնային չեկ։\n\n"

            "📜 Հին չեկերը կրկին ստանալու համար գրեք /history։\n\n"

            "💎 <b>DASH DEPOSIT SYSTEM</b>",

            parse_mode="HTML"
        )

        if is_new_address:

            send_last_10_receipts(
                user_id,
                address
            )

    except Exception as error:

        print("ADDRESS REGISTRATION ERROR:", repr(error))

        bot.send_message(
            message.chat.id,

            "⚠️ Հասցեի գրանցման ժամանակ սխալ առաջացավ։\n"
            "Խնդրում ենք փորձել ավելի ուշ։"
        )


# ==================================================
# 20. WEBHOOK
# ==================================================

@app.route(
    f"/{BOT_TOKEN}",
    methods=["POST"]
)
def webhook():

    try:

        update = telebot.types.Update.de_json(
            request.get_json()
        )

        bot.process_new_updates([update])

        return "OK", 200

    except Exception as error:

        print("WEBHOOK ERROR:", repr(error))

        return "ERROR", 500


@app.route("/", methods=["GET"])
def home():

    return "💎 DASH DEPOSIT SYSTEM ACTIVE", 200


# ==================================================
# 21. ԱՇԽԱՏԱՆՔԻ ՄԵԿՆԱՐԿ
# ==================================================

def start_background_monitor():

    global monitor_started

    with monitor_lock:

        if monitor_started:
            return

        monitor_started = True

    threading.Thread(
        target=monitor,
        daemon=True,
        name="dash-monitor"
    ).start()


def setup_webhook():

    try:

        webhook_url = (
            f"{WEBHOOK_URL.rstrip('/')}/{BOT_TOKEN}"
        )

        bot.set_webhook(
            url=webhook_url
        )

        print("WEBHOOK SET SUCCESSFULLY")

    except Exception as error:

        print("WEBHOOK ERROR:", repr(error))


start_background_monitor()
setup_webhook()


if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5000))
    )
