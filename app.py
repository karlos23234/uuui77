
import os
import re
import time
import html
import sqlite3
import threading
import requests
import telebot

from flask import Flask, request
from datetime import datetime, timezone

# ==================================================
# ԿԱՐԳԱՎՈՐՈՒՄՆԵՐ
# ==================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")

DATABASE = "dash_database.db"

MIN_CONFIRMATIONS = 1
CHECK_INTERVAL = 20

INSIGHT_API = "https://insight.dash.org/insight-api"
PRICE_API = "https://api.coingecko.com/api/v3/simple/price"

if not BOT_TOKEN or not WEBHOOK_URL:
    raise ValueError(
        "Սահմանեք BOT_TOKEN և WEBHOOK_URL"
    )

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

# Միայն մեկ մոնիտոր աշխատեցնելու համար
monitor_lock = threading.Lock()


# ==================================================
# ՏՎՅԱԼՆԵՐԻ ԲԱԶԱ
# ==================================================

def database():

    return sqlite3.connect(
        DATABASE,
        timeout=30
    )


def init_database():

    with database() as con:

        con.execute("""
            CREATE TABLE IF NOT EXISTS addresses (
                chat_id INTEGER NOT NULL,
                address TEXT NOT NULL,
                PRIMARY KEY (chat_id, address)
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


# ==================================================
# DASH API
# ==================================================

def api_get(endpoint, params=None):

    try:

        response = requests.get(
            f"{INSIGHT_API}/{endpoint.lstrip('/')}",
            params=params,
            timeout=20
        )

        response.raise_for_status()

        return response.json()

    except Exception as error:

        print("DASH API սխալ:", error)

        return None


# ==================================================
# ՀԱՍՑԵԻ ՍՏՈՒԳՈՒՄ
# ==================================================

def valid_address(address):

    return bool(
        re.fullmatch(
            r"[X7][1-9A-HJ-NP-Za-km-z]{25,33}",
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
# DASH ԳԻՆ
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

        return float(
            response.json()["dash"]["usd"]
        )

    except Exception as error:

        print("Գնի ստուգման սխալ:", error)

        return None


# ==================================================
# ԳՈՐԾԱՐՔՆԵՐԻ ՍՏԱՑՈՒՄ
# ==================================================

def get_transactions(address):

    data = api_get(
        "txs/",
        {"address": address}
    )

    if isinstance(data, dict):

        return data.get("txs", [])

    if isinstance(data, list):

        return data

    return []


def get_transaction(txid):

    data = api_get(
        f"tx/{txid}"
    )

    if isinstance(data, dict):

        return data

    return None


# ==================================================
# ԳՈՐԾԱՐՔԻ ՎԵՐԼՈՒԾՈՒԹՅՈՒՆ
# ==================================================

def transaction_info(tx, address):

    amount = 0.0

    # Ստացողի գումարի հաշվարկ

    for output in tx.get("vout", []):

        script = output.get(
            "scriptPubKey", {}
        )

        addresses = script.get(
            "addresses", []
        )

        if isinstance(addresses, str):
            addresses = [addresses]

        if script.get("address"):
            addresses.append(script["address"])

        if address in addresses:

            amount += float(
                output.get("value", 0)
            )

    if amount <= 0:
        return None

    # Ուղարկողի հասցե

    senders = []

    for vin in tx.get("vin", []):

        sender = vin.get("addr")

        if not sender:

            sender_addresses = vin.get(
                "addresses", []
            )

            if sender_addresses:
                sender = sender_addresses[0]

        if sender and sender not in senders:
            senders.append(sender)

    sender_text = (
        ", ".join(senders)
        if senders else "Անհայտ"
    )

    # Ամսաթիվ

    timestamp = (
        tx.get("blocktime")
        or tx.get("time")
    )

    if timestamp:

        tx_time = datetime.fromtimestamp(
            timestamp,
            timezone.utc
        ).strftime("%Y-%m-%d %H:%M:%S UTC")

    else:

        tx_time = "Անհայտ"

    return {

        "amount": amount,

        "sender": sender_text,

        "confirmations": int(
            tx.get("confirmations", 0)
        ),

        "time": tx_time,

        "txid": tx.get("txid")

    }


# ==================================================
# ՀԱՍՑԵՆԵՐԻ ԳՐԱՆՑՈՒՄ
# ==================================================

def register_address(chat_id, address):

    transactions = get_transactions(address)

    with database() as con:

        # Գրանցման պահին արդեն հաստատված
        # հին գործարքները չեկ չեն առաջացնի

        for item in transactions:

            txid = item.get("txid")

            confirmations = int(
                item.get("confirmations", 0)
            )

            if (
                txid
                and confirmations >= MIN_CONFIRMATIONS
            ):

                con.execute(
                    """
                    INSERT OR IGNORE INTO receipts
                    (address, txid, status)
                    VALUES (?, ?, 'sent')
                    """,
                    (address, txid)
                )

        con.execute(
            """
            INSERT OR IGNORE INTO addresses
            (chat_id, address)
            VALUES (?, ?)
            """,
            (chat_id, address)
        )


def get_addresses():

    with database() as con:

        return con.execute(
            """
            SELECT chat_id, address
            FROM addresses
            """
        ).fetchall()


# ==================================================
# ՉԵԿԻ ԳՐԱՆՑՈՒՄ
# ==================================================

def create_receipt(address, txid):

    with database() as con:

        cursor = con.execute(
            """
            INSERT OR IGNORE INTO receipts
            (address, txid, status)
            VALUES (?, ?, 'pending')
            """,
            (address, txid)
        )

        if cursor.rowcount == 0:
            return None

        return cursor.lastrowid


def mark_receipt_sent(receipt_id):

    with database() as con:

        con.execute(
            """
            UPDATE receipts
            SET status='sent'
            WHERE id=?
            """,
            (receipt_id,)
        )


# ==================================================
# ԳԵՂԵՑԻԿ ՀԱՅԵՐԵՆ ՉԵԿ
# ==================================================

def send_receipt(
    chat_id,
    address,
    info,
    receipt_id
):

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
# ԱՎԱՐՏՎԱԾ ՉԵԿԵՐԻ ՎԵՐԱՈՒՂԱՐԿՈՒՄ
# ==================================================

def retry_pending_receipts():

    with database() as con:

        pending = con.execute(
            """
            SELECT id, address
            FROM receipts
            WHERE status='pending'
            """
        ).fetchall()

    for receipt_id, address in pending:

        with database() as con:

            owner = con.execute(
                """
                SELECT chat_id
                FROM addresses
                WHERE address=?
                """,
                (address,)
            ).fetchone()

            receipt = con.execute(
                """
                SELECT txid
                FROM receipts
                WHERE id=?
                """,
                (receipt_id,)
            ).fetchone()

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

            print("Չեկի ուղարկման սխալ:", error)


# ==================================================
# ԱՎՏՈՄԱՏ ՀԵՏԵՎՈՒՄ
# ==================================================

def monitor():

    while True:

        try:

            if not monitor_lock.acquire(
                blocking=False
            ):

                time.sleep(CHECK_INTERVAL)
                continue

            try:

                # Նախ ուղարկել չուղարկված չեկերը

                retry_pending_receipts()

                subscriptions = get_addresses()

                for chat_id, address in subscriptions:

                    transactions = get_transactions(
                        address
                    )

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

                        info = transaction_info(
                            tx,
                            address
                        )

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

                            mark_receipt_sent(
                                receipt_id
                            )

                            print(
                                f"Նոր չեկ #{receipt_id}"
                            )

                        except Exception as error:

                            print(
                                "Telegram ուղարկման սխալ:",
                                error
                            )

            finally:

                monitor_lock.release()

        except Exception as error:

            print("Monitor error:", error)

        time.sleep(CHECK_INTERVAL)


# ==================================================
# TELEGRAM START
# ==================================================

@bot.message_handler(
    commands=["start"]
)
def start_cmd(message):

    bot.send_message(

        message.chat.id,

        "💎 <b>ԲԱՐԻ ԳԱԼՈՒՍՏ DASH ՀԱՄԱԿԱՐԳ</b>\n\n"

        "Բարև Ձեզ 👋\n\n"

        "Մեր համակարգը հնարավորություն է տալիս "
        "հետևել Ձեր DASH դրամապանակի մուտքային "
        "փոխանցումներին։\n\n"

        "📥 Խնդրում ենք ուղարկել Ձեր DASH հասցեն։\n\n"

        "✅ Հասցեի ընդունումից հետո "
        "հետևումը կսկսվի ավտոմատ կերպով։\n\n"

        "📬 Յուրաքանչյուր նոր հաստատված փոխանցման "
        "համար կստանաք գեղեցիկ էլեկտրոնային չեկ։",

        parse_mode="HTML"
    )


# ==================================================
# ՀԱՍՑԵԻ ԸՆԴՈՒՆՈՒՄ
# ==================================================

@bot.message_handler(
    content_types=["text"],
    func=lambda m: not m.text.startswith("/")
)
def address_handler(message):

    address = message.text.strip()

    chat_id = message.chat.id

    if not valid_address(address):

        bot.send_message(

            chat_id,

            "❌ <b>ՍԽԱԼ ՀԱՍՑԵ</b>\n\n"

            "Ուղարկված հասցեն չի համապատասխանում "
            "DASH հասցեի ձևաչափին։\n\n"

            "Խնդրում ենք կրկին ստուգել այն։",

            parse_mode="HTML"
        )

        return

    bot.send_message(

        chat_id,

        "⏳ Խնդրում ենք սպասել։\n"
        "Ստուգում ենք Ձեր դրամապանակի հասցեն..."
    )

    if not verify_address(address):

        bot.send_message(

            chat_id,

            "❌ Հասցեն չի հաստատվել։\n\n"
            "Խնդրում ենք ստուգել հասցեն "
            "և կրկին ուղարկել։"
        )

        return

    try:

        register_address(
            chat_id,
            address
        )

        bot.send_message(

            chat_id,

            "💎 <b>ՀԱՍՑԵՆ ՀԱՋՈՂՈՒԹՅԱՄԲ ԸՆԴՈՒՆՎԵԼ Է</b>\n\n"

            "━━━━━━━━━━━━━━━━━━\n"

            "📥 <b>Ձեր DASH հասցեն</b>\n"

            f"<code>{html.escape(address)}</code>\n\n"

            "━━━━━━━━━━━━━━━━━━\n"

            "🟢 <b>ՀԵՏԵՎՈՒՄԸ ՄԻԱՑՎԱԾ Է</b>\n\n"

            "Այսուհետ նոր հաստատված մուտքային "
            "փոխանցումների դեպքում կստանաք "
            "էլեկտրոնային չեկեր հենց այստեղ։\n\n"

            "📬 Ձեր վճարումների պատմությունը "
            "կստանաք ավտոմատ կերպով։\n\n"

            "💎 <b>DASH DEPOSIT SYSTEM</b>",

            parse_mode="HTML"
        )

    except Exception as error:

        print("Registration error:", error)

        bot.send_message(
            chat_id,
            "⚠️ Հասցեի գրանցման ժամանակ սխալ առաջացավ։"
        )


# ==================================================
# STOP COMMAND
# ==================================================

@bot.message_handler(
    commands=["stop"]
)
def stop_cmd(message):

    with database() as con:

        con.execute(
            """
            DELETE FROM addresses
            WHERE chat_id=?
            """,
            (message.chat.id,)
        )

    bot.send_message(

        message.chat.id,

        "⛔ Ձեր բոլոր հասցեների հետևումը դադարեցված է։\n\n"
        "Նորից սկսելու համար սեղմեք /start։"
    )


# ==================================================
# WEBHOOK
# ==================================================

@app.route(
    f"/{BOT_TOKEN}",
    methods=["POST"]
)
def webhook():

    update = telebot.types.Update.de_json(
        request.get_json()
    )

    bot.process_new_updates([update])

    return "OK", 200


@app.route("/", methods=["GET"])
def home():

    return "💎 DASH DEPOSIT SYSTEM ACTIVE", 200


# ==================================================
# ՄԵԿՆԱՐԿ
# ==================================================

if __name__ == "__main__":

    print("DASH համակարգը գործարկվում է...")

    threading.Thread(
        target=monitor,
        daemon=True
    ).start()

    bot.remove_webhook()

    bot.set_webhook(
        url=f"{WEBHOOK_URL.rstrip('/')}/{BOT_TOKEN}"
    )

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5000))
    )
