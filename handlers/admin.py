"""Панель администратора: записи на сегодня, завтра, неделю и отмена с уведомлением клиента."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from html import escape
from itertools import groupby

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import clock
import config
import keyboards as kb
from db import Booking, Database
from notify import edit
from texts import booking_card, date_long, master_name, service_title

log = logging.getLogger(__name__)
router = Router(name="admin")
router.message.filter(F.from_user.id.in_(config.ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(config.ADMIN_IDS))

VIEW_TITLES = {"today": "сегодня", "tomorrow": "завтра", "week": "ближайшие 7 дней"}
MAX_TEXT = 3800  # лимит сообщения Telegram — 4096 символов


def view_range(view: str, now: datetime) -> tuple[datetime, datetime]:
    today = datetime.combine(now.date(), datetime.min.time())
    if view == "tomorrow":
        return today + timedelta(days=1), today + timedelta(days=2)
    if view == "week":
        return today, today + timedelta(days=7)
    return today, today + timedelta(days=1)


def bookings_text(bookings: list[Booking], view: str) -> str:
    title = f"<b>Записи на {VIEW_TITLES[view]}</b>"
    if not bookings:
        return f"{title}\n\nЗаписей нет."
    parts = [f"{title} · всего {len(bookings)}"]
    for day, items in groupby(bookings, key=lambda b: b.start.date()):
        parts.append(f"\n<b>{date_long(day).capitalize()}</b>")
        for b in items:
            parts.append(
                f"№{b.id} · {b.start:%H:%M}–{b.end:%H:%M} · {escape(service_title(b.service_id))}\n"
                f"    мастер {escape(master_name(b.master_id))} · {escape(b.client_name)}, {escape(b.phone)}"
            )
    text = "\n".join(parts)
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "\n…список обрезан"


def menu_view() -> tuple[str, InlineKeyboardMarkup]:
    return f"<b>Панель администратора</b> · {escape(config.BUSINESS_NAME)}\n\nКакие записи показать?", kb.admin_menu()


def list_view(db: Database, view: str) -> tuple[str, InlineKeyboardMarkup]:
    bookings = db.bookings_between(*view_range(view, clock.now()))
    return bookings_text(bookings, view), kb.admin_bookings(bookings, view)


@router.message(Command("admin"))
async def admin_menu(message: Message) -> None:
    text, markup = menu_view()
    await message.answer(text, reply_markup=markup)


@router.callback_query(kb.AdminViewCb.filter())
async def admin_view(cb: CallbackQuery, callback_data: kb.AdminViewCb, db: Database) -> None:
    if callback_data.view == "menu":
        await edit(cb, *menu_view())
    else:
        await edit(cb, *list_view(db, callback_data.view))
    await cb.answer()


@router.callback_query(kb.AdminCancelCb.filter())
async def admin_cancel(cb: CallbackQuery, callback_data: kb.AdminCancelCb, db: Database, bot: Bot) -> None:
    booking = db.get(callback_data.id)
    if not booking or booking.status != "active":
        await cb.answer("Запись уже отменена", show_alert=True)
        return

    if callback_data.step == "ask":
        await edit(
            cb,
            f"Отменить запись №{booking.id}? Клиент получит уведомление.\n\n{booking_card(booking, with_client=True)}",
            kb.yes_no(kb.AdminCancelCb, booking.id),
        )
    elif callback_data.step == "no":
        await edit(cb, *menu_view())
    elif db.cancel(booking.id):
        await edit(cb, f"❌ Запись №{booking.id} отменена. Клиент уведомлён.\n\n{booking_card(booking, with_client=True)}")
        try:
            await bot.send_message(
                booking.user_id,
                "😔 <b>Ваша запись отменена</b>\n\n"
                f"{booking_card(booking)}\n\n"
                "Приносим извинения. Выберите другое удобное время: /book",
            )
        except TelegramAPIError as e:
            log.warning("Не удалось уведомить клиента %s: %s", booking.user_id, e)
    await cb.answer()
