Python
import asyncio
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from bot.config import load_config
from bot.db import Database
from bot.rates import DashRateService


async def main() -> None:
    cfg = load_config()
    db = Database(cfg.db_path)
    await db.init()

    rate_service = DashRateService(ttl=cfg.rate_cache_ttl)
    bot = Bot(token=cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()

    dp["db"] = db
    dp["rates"] = rate_service
    dp["admin_ids"] = cfg.admin_ids

    # Այստեղ միացրեք user_router-ը և admin_router-ը
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
