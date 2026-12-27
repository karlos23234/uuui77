import os
from dotenv import load_dotenv

load_dotenv()

# Telegram Bot կոնֆիգուրացիա
BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', 'YOUR_BOT_TOKEN_HERE')
BOT_USERNAME = os.getenv('TELEGRAM_BOT_USERNAME', 'YourBotUsername')

# Տվյալների բազա
DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///shop.db')

# Հայաստանի քաղաքներ
ARMENIAN_CITIES = [
    'Երևան', 'Գյումրի', 'Վանաձոր', 'Վաղարշապատ', 'Հրազդան',
    'Աբովյան', 'Կապան', 'Արմավիր', 'Գավառ', 'Արտաշատ',
    'Իջևան', 'Չարենցավան', 'Սևան', 'Գորիս', 'Մասիս',
    'Աշտարակ', 'Արարատ', 'Դիլիջան', 'Սիսիան', 'Ալավերդի',
    'Ստեփանավան', 'Մարտունի', 'Սպիտակ', 'Վարդենիս', 'Եղեգնաձոր'
]

# Ադմինների ID-ներ (Telegram user IDs)
ADMIN_IDS = [int(id) for id in os.getenv('ADMIN_IDS', '123456789').split(',')]

# DASH API
DASH_API_URL = "https://api.coingecko.com/api/v3/simple/price?ids=dash&vs_currencies=usd"
