"""Botni ishga tushirish: python -m app.bot

Pilot uchun long polling ishlatiladi — ochiq HTTPS manzil kerak emas.
Bot va API alohida jarayonlar, bitta bazadan foydalanadi.
"""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from app.bot.handlers import build_router
from app.config import settings
from app.db.session import SessionLocal


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN sozlanmagan (.env faylini tekshiring)")

    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(build_router(SessionLocal))
    await bot.set_my_commands([BotCommand(command="start", description="Bosh sahifa")])
    await bot.delete_webhook(drop_pending_updates=False)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
