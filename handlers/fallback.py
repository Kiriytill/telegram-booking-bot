"""Ответ на всё, что не обработали другие роутеры."""
from aiogram import Router
from aiogram.types import CallbackQuery, Message

import keyboards as kb

router = Router(name="fallback")


@router.message()
async def unknown_message(message: Message) -> None:
    await message.answer("Я понимаю только кнопки меню 🙂 Выберите действие ниже.", reply_markup=kb.main_menu())


@router.callback_query()
async def unknown_callback(cb: CallbackQuery) -> None:
    await cb.answer("Эта кнопка больше не работает", show_alert=True)
