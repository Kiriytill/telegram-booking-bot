"""Отправка сообщений администраторам и безопасное редактирование сообщений."""
from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config

log = logging.getLogger(__name__)


async def notify_admins(bot: Bot, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> None:
    for admin_id in config.ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, reply_markup=reply_markup)
        except TelegramAPIError as e:
            # Админ мог не запустить бота или заблокировать его — запись при этом не теряется
            log.warning("Не удалось уведомить администратора %s: %s", admin_id, e)


async def edit(cb: CallbackQuery, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> None:
    """Меняет сообщение с кнопками. Если сообщение слишком старое — отправляет новое."""
    if isinstance(cb.message, Message):
        try:
            await cb.message.edit_text(text, reply_markup=reply_markup)
            return
        except TelegramBadRequest as e:
            if "message is not modified" in str(e):
                return
            log.info("Не удалось отредактировать сообщение, отправляю новое: %s", e)
    await cb.bot.send_message(cb.from_user.id, text, reply_markup=reply_markup)
