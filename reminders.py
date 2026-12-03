"""Фоновая задача: раз в минуту проверяет, кому пора напомнить о визите."""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError

import clock
import config
from db import Database
from texts import booking_card, relative_day

log = logging.getLogger(__name__)


async def send_due_reminders(bot: Bot, db: Database) -> int:
    """Отправляет наступившие напоминания. Возвращает число отправленных."""
    now = clock.now()
    sent = 0
    for booking, kinds in db.due_reminders(now):
        text = (
            f"🔔 <b>Напоминаем о записи {relative_day(booking.start.date(), now.date())} "
            f"в {booking.start:%H:%M}</b>\n\n"
            f"{booking_card(booking)}\n\n"
            f"📍 {config.BUSINESS_ADDRESS}\n"
            "Если планы изменились, отмените запись в разделе «🗂 Мои записи» — мы предложим время другому клиенту."
        )
        try:
            await bot.send_message(booking.user_id, text)
            sent += 1
        except TelegramForbiddenError:
            log.info("Клиент %s заблокировал бота, напоминание пропущено", booking.user_id)
        except TelegramAPIError as e:
            log.warning("Не удалось отправить напоминание по записи %s: %s", booking.id, e)
            continue  # попробуем снова на следующей проверке
        # Если бот был выключен и наступило сразу несколько напоминаний — шлём одно
        db.mark_reminded(booking.id, kinds)
    return sent


async def reminder_loop(bot: Bot, db: Database, interval: int = 60) -> None:
    while True:
        try:
            await send_due_reminders(bot, db)
        except Exception:  # noqa: BLE001 — фоновая задача не должна падать
            log.exception("Ошибка при отправке напоминаний")
        await asyncio.sleep(interval)
