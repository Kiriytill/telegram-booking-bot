"""Список своих записей и отмена."""
from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import clock
import keyboards as kb
from db import Database
from notify import edit, notify_admins
from texts import booking_card

router = Router(name="my_bookings")


def my_view(db: Database, user_id: int) -> tuple[str, InlineKeyboardMarkup | None]:
    bookings = db.upcoming_for_user(user_id, clock.now())
    if not bookings:
        return "У вас нет предстоящих записей.\n\nЗаписаться: «📅 Записаться» или /book", None
    cards = "\n\n".join(f"<b>№{b.id}</b>\n{booking_card(b)}" for b in bookings)
    return f"<b>Ваши записи</b>\n\n{cards}", kb.my_bookings(bookings)


@router.message(Command("my"))
@router.message(F.text == kb.BTN_MY)
async def my_bookings(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, markup = my_view(db, message.from_user.id)
    await message.answer(text, reply_markup=markup or kb.main_menu())


@router.callback_query(kb.MyCb.filter())
async def on_cancel_step(cb: CallbackQuery, callback_data: kb.MyCb, db: Database, bot: Bot) -> None:
    booking = db.get(callback_data.id)
    own_active = booking and booking.user_id == cb.from_user.id and booking.status == "active"

    if callback_data.step == "no" or not own_active or booking.start <= clock.now():
        await edit(cb, *my_view(db, cb.from_user.id))
        if callback_data.step == "no":
            await cb.answer()
        else:
            await cb.answer("Эта запись уже неактуальна", show_alert=True)
        return

    if callback_data.step == "ask":
        await edit(cb, f"Отменить запись?\n\n{booking_card(booking)}", kb.yes_no(kb.MyCb, booking.id))
        await cb.answer()
        return

    # step == "yes"
    if db.cancel(booking.id):
        await edit(cb, f"❌ <b>Запись отменена</b>\n\n{booking_card(booking)}\n\nБудем рады видеть вас в другой раз!")
        await notify_admins(bot, f"❌ <b>Клиент отменил запись №{booking.id}</b>\n\n{booking_card(booking, with_client=True)}")
    await cb.answer()
