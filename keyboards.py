"""Клавиатуры и данные inline-кнопок."""
from __future__ import annotations

from datetime import date, datetime

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

import config
from db import Booking
from texts import WEEKDAYS_SHORT, date_button, price

# ---------- Кнопки главного меню ----------
BTN_BOOK = "📅 Записаться"
BTN_MY = "🗂 Мои записи"
BTN_PRICES = "💈 Услуги и цены"
BTN_CONTACTS = "📍 Контакты"
BTN_CANCEL = "↩️ Отменить запись"
BTN_SEND_PHONE = "📱 Отправить номер"
MENU_BUTTONS = {BTN_BOOK, BTN_MY, BTN_PRICES, BTN_CONTACTS, BTN_CANCEL}


# ---------- Данные inline-кнопок ----------
class ServiceCb(CallbackData, prefix="svc"):
    id: str


class MasterCb(CallbackData, prefix="mst"):
    id: str


class DayCb(CallbackData, prefix="day"):
    d: str  # ГГГГММДД


class TimeCb(CallbackData, prefix="tm"):
    t: str  # ЧЧММ


class NavCb(CallbackData, prefix="nav"):
    to: str  # services | masters | days | times | cancel


class ConfirmCb(CallbackData, prefix="cf"):
    action: str  # ok | edit


class MyCb(CallbackData, prefix="my"):
    id: int
    step: str  # ask | yes | no


class AdminViewCb(CallbackData, prefix="adv"):
    view: str  # today | tomorrow | week


class AdminCancelCb(CallbackData, prefix="adc"):
    id: int
    step: str  # ask | yes | no


def _nav(text: str, to: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=NavCb(to=to).pack())


# ---------- Reply-клавиатуры ----------
def main_menu() -> ReplyKeyboardMarkup:
    kb = ReplyKeyboardBuilder()
    for text in (BTN_BOOK, BTN_MY, BTN_PRICES, BTN_CONTACTS):
        kb.button(text=text)
    kb.adjust(1, 1, 2)
    return kb.as_markup(resize_keyboard=True, input_field_placeholder="Выберите действие")


def contact_request() -> ReplyKeyboardMarkup:
    kb = ReplyKeyboardBuilder()
    kb.button(text=BTN_SEND_PHONE, request_contact=True)
    kb.button(text=BTN_CANCEL)
    kb.adjust(1)
    return kb.as_markup(resize_keyboard=True, one_time_keyboard=True)


def cancel_only() -> ReplyKeyboardMarkup:
    kb = ReplyKeyboardBuilder()
    kb.button(text=BTN_CANCEL)
    return kb.as_markup(resize_keyboard=True, input_field_placeholder="Ваше имя")


# ---------- Шаги записи ----------
def services() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in config.SERVICES:
        kb.button(text=f"{s.title} · {price(s.price)}", callback_data=ServiceCb(id=s.id))
    kb.adjust(1)
    kb.row(_nav("✖ Отмена", "cancel"))
    return kb.as_markup()


def masters() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for m in config.MASTERS:
        kb.button(text=f"{m.name} — {m.about}", callback_data=MasterCb(id=m.id))
    kb.adjust(1)
    kb.row(_nav("← Назад", "services"), _nav("✖ Отмена", "cancel"))
    return kb.as_markup()


def days(available: list[date], today: date) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for d in available:
        kb.button(text=date_button(d, today), callback_data=DayCb(d=d.strftime("%Y%m%d")))
    kb.adjust(3)
    kb.row(_nav("← Назад", "masters"), _nav("✖ Отмена", "cancel"))
    return kb.as_markup()


def times(slots: list[datetime]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for t in slots:
        kb.button(text=t.strftime("%H:%M"), callback_data=TimeCb(t=t.strftime("%H%M")))
    kb.adjust(4)
    kb.row(_nav("← Другой день", "days"), _nav("✖ Отмена", "cancel"))
    return kb.as_markup()


def confirm() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Подтвердить запись", callback_data=ConfirmCb(action="ok"))
    kb.button(text="✏️ Изменить имя или телефон", callback_data=ConfirmCb(action="edit"))
    kb.adjust(1)
    kb.row(_nav("← Другое время", "times"), _nav("✖ Отмена", "cancel"))
    return kb.as_markup()


# ---------- Мои записи ----------
def my_bookings(bookings: list[Booking]) -> InlineKeyboardMarkup | None:
    if not bookings:
        return None
    kb = InlineKeyboardBuilder()
    for b in bookings:
        kb.button(
            text=f"✖ Отменить: {WEEKDAYS_SHORT[b.start.weekday()]} {b.start:%d.%m, %H:%M}",
            callback_data=MyCb(id=b.id, step="ask"),
        )
    kb.adjust(1)
    return kb.as_markup()


def yes_no(cb_class: type[MyCb] | type[AdminCancelCb], booking_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Да, отменить", callback_data=cb_class(id=booking_id, step="yes"))
    kb.button(text="Нет, оставить", callback_data=cb_class(id=booking_id, step="no"))
    kb.adjust(2)
    return kb.as_markup()


# ---------- Администратор ----------
def admin_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Сегодня", callback_data=AdminViewCb(view="today"))
    kb.button(text="Завтра", callback_data=AdminViewCb(view="tomorrow"))
    kb.button(text="7 дней", callback_data=AdminViewCb(view="week"))
    kb.adjust(3)
    return kb.as_markup()


def admin_bookings(bookings: list[Booking], view: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for b in bookings[:30]:
        kb.button(text=f"✖ №{b.id} · {b.start:%d.%m %H:%M}", callback_data=AdminCancelCb(id=b.id, step="ask"))
    kb.adjust(2)
    kb.row(
        InlineKeyboardButton(text="🔄 Обновить", callback_data=AdminViewCb(view=view).pack()),
        InlineKeyboardButton(text="← Меню", callback_data=AdminViewCb(view="menu").pack()),
    )
    return kb.as_markup()


def admin_booking_actions(booking_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✖ Отменить запись", callback_data=AdminCancelCb(id=booking_id, step="ask"))
    return kb.as_markup()
