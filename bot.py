"""Точка входа: python bot.py"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

import config
from db import Database
from handlers import build_router
from reminders import reminder_loop

log = logging.getLogger("bot")

COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="book", description="Записаться"),
    BotCommand(command="my", description="Мои записи"),
    BotCommand(command="prices", description="Услуги и цены"),
    BotCommand(command="contacts", description="Адрес и телефон"),
]


def build_dispatcher(db: Database) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp["db"] = db  # попадает в обработчики как параметр db
    dp.include_router(build_router())

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        log.exception("Ошибка при обработке обновления", exc_info=event.exception)
        return True

    return dp


def use_system_certificates() -> None:
    """Проверять HTTPS по сертификатам системы.

    Нужно, если антивирус или корпоративный прокси подменяет сертификаты
    (например, Kaspersky): Windows им доверяет, а встроенный набор Python — нет.
    Проверка сертификатов при этом остаётся включённой.
    """
    try:
        import truststore

        truststore.inject_into_ssl()
    except ImportError:
        pass


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not config.BOT_TOKEN:
        raise SystemExit("Не задан BOT_TOKEN. Скопируйте .env.example в .env и вставьте токен от @BotFather.")
    if not config.ADMIN_IDS:
        log.warning("ADMIN_IDS не задан — уведомления о новых записях никому не придут.")

    use_system_certificates()
    db = Database(config.DB_PATH)
    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher(db)

    await bot.set_my_commands(COMMANDS)
    reminders = asyncio.create_task(reminder_loop(bot, db))
    me = await bot.get_me()
    log.info("Бот @%s запущен", me.username)
    try:
        await dp.start_polling(bot)
    finally:
        reminders.cancel()
        await bot.session.close()
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
