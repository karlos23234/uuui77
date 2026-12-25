
import os
import re
import time
import html
import sqlite3
import threading
import requests
import telebot

from flask import Flask, request
from datetime import datetime, timezone, timedelta

# ==================================================
# 1. ԿԱՐԳԱՎՈՐՈՒՄՆԵՐ
# ==================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
PIN_CODE = os.getenv("PIN_CODE", "0101")

DATABASE = os.getenv("DATABASE_PATH", "dash_database.db")

MIN_CONFIRMATIONS = 1
CHECK_INTERVAL = 30
HISTORY_LIMIT = 10

INSIGHT_API = "https://insight.dash.org/insight-api"
PRICE_API = "https://api.coingecko.com/api/v3/simple/price"

if not BOT_TOKEN or not WEBHOOK_URL:
    raise ValueError("Սահմանեք BOT_TOKEN և WEBHOOK_URL")

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

pending_pin = set()

monitor_started = False
monitor_lock = threading.Lock()

session = requests.Session()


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

        print("DASH API ERROR:", error)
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
# 5. DASH ԳԻՆ
# ==================================================

def get_dash_price():

    try:

        response = session.get(
            PRICE_API,
            params={
                "ids": "dash",
                "vs_currencies": "usd"
            },
            timeout=15
        )

        response.raise_for_status()

        return float(response.json()["dash"]["usd"])

    except Exception as error:

        print("PRICE ERROR:", error)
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
# 7. ԳՈՐԾԱՐՔԻ ՏՎՅԱԼՆԵՐ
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

    timestamp = tx.get("blocktime") or tx.get("time")

    if timestamp:

        armenia_time = datetime.fromtimestamp(
            timestamp,
            timezone.utc
        ).astimezone(
            timezone(timedelta(hours=4))
        )

        tx_time = armenia_time.strftime(
            "%Y-%m-%d %H:%M:%S"
        )

    else:
        tx_time = "Անհայտ"

    return {
        "amount": amount,
        "sender": sender_text,
        "confirmations": int(tx.get("confirmations", 0)),
        "time": tx_time,
        "txid": tx.get("txid")
    }


# ==================================================
# 8. ՀԱՍՑԵԻ ԳՐԱՆՑՈՒՄ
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
# 9. ՀԱՍՑԵՆԵՐԻ ՑԱՆԿ
# ==================================================

def get_addresses():

    with database() as con:

        return con.execute("""
            SELECT chat_id, address
            FROM addresses
        """).fetchall()


# ==================================================
# 10. ՉԵԿԻ ՍՏԵՂԾՈՒՄ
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


def mark_receipt_sent(receipt_id):

    with database() as con:

        con.execute("""
            UPDATE receipts
            SET status='sent'
            WHERE id=?
        """, (receipt_id,))


# ==================================================
# 11. ԳԵՂԵՑԻԿ ՀԱՅԵՐԵՆ ՉԵԿ
# ==================================================

def send_receipt(chat_id, address, info, receipt_id):

    price = get_dash_price()

    if price is not None:

        usd = info["amount"] * price
        usd_text = f"${usd:.2f}"

    else:
        usd_text = "Հասանելի չէ"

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

        f"<code>{html.escape(info['txid'])}</code>\n\n"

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
# 12. ՎԵՐՋԻՆ 10 ՀԻՆ ՉԵԿԵՐ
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

    # Վերջին 10 գործարքները
    last_10 = transactions[:HISTORY_LIMIT]

    # Հինից նոր հերթականությամբ
    last_10 = list(reversed(last_10))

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

            receipt_id = create_receipt(
                address,
                txid
            )

            if receipt_id is None:
                continue

            try:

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

                print("HISTORY SEND ERROR:", error)

        except Exception as error:

            print("HISTORY TRANSACTION ERROR:", error)

    bot.send_message(
        chat_id,
        "━━━━━━━━━━━━━━━━━━\n"
        "✅ <b>ՊԱՏՄՈՒԹՅԱՆ ՈՒՂԱՐԿՈՒՄՆ ԱՎԱՐՏՎԵՑ</b>\n\n"
        f"📬 Հաջողությամբ ուղարկված չեկեր՝ <b>{sent_count}</b>\n\n"
        "💎 DASH DEPOSIT SYSTEM",
        parse_mode="HTML"
    )


# ==================================================
# 13. ՉՈՒՂԱՐԿՎԱԾ ՉԵԿԵՐԻ ԿՐԿՆՈՒՄ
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

            send_receipt(
                chat_id,
                address,
                info,
                receipt_id
            )

            mark_receipt_sent(receipt_id)

        except Exception as error:

            print("PENDING RECEIPT ERROR:", error)


# ==================================================
# 14. ԱՎՏՈՄԱՏ ՀԵՏԵՎՈՒՄ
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

                        print("TELEGRAM SEND ERROR:", error)

        except Exception as error:

            print("MONITOR ERROR:", error)

        time.sleep(CHECK_INTERVAL)


# ==================================================
# 15. TELEGRAM /START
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
# 16. TELEGRAM /STOP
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
# 17. TELEGRAM ՏԵՔՍՏԱՅԻՆ ՀԱՂՈՐԴԱԳՐՈՒԹՅՈՒՆՆԵՐ
# ==================================================

@bot.message_handler(
    content_types=["text"],
    func=lambda message: True
)
def handle_text(message):

    user_id = message.from_user.id
    text = message.text.strip()

    # PIN-ի ստուգում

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

    # Թույլտվության ստուգում

    if not is_authorized(user_id):

        bot.send_message(
            message.chat.id,
            "🔐 Մուտք գործելու համար սեղմեք /start։"
        )

        return

    # Հասցեի ստուգում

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

            "📚 Ստուգում ենք վերջին 10 հին փոխանցումները։\n\n"

            "📬 Նոր հաստատված փոխանցումների դեպքում "
            "կստանաք էլեկտրոնային չեկ։\n\n"

            "💎 <b>DASH DEPOSIT SYSTEM</b>",

            parse_mode="HTML"
        )

        # Հին չեկերը ուղարկում ենք միայն
        # նոր հասցեի առաջին գրանցման ժամանակ։

        if is_new_address:

            send_last_10_receipts(
                user_id,
                address
            )

    except Exception as error:

        print("ADDRESS REGISTRATION ERROR:", error)

        bot.send_message(
            message.chat.id,

            "⚠️ Հասցեի գրանցման ժամանակ սխալ առաջացավ։\n"
            "Խնդրում ենք փորձել ավելի ուշ։"
        )


# ==================================================
# 18. WEBHOOK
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

        print("WEBHOOK ERROR:", error)

        return "ERROR", 500


@app.route("/", methods=["GET"])
def home():

    return "💎 DASH DEPOSIT SYSTEM ACTIVE", 200


# ==================================================
# 19. ԱՇԽԱՏԱՆՔԻ ՄԵԿՆԱՐԿ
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

        print("WEBHOOK ERROR:", error)


start_background_monitor()
setup_webhook()


if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5000))
    )
