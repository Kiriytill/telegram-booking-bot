"""Форматирование дат, цен, телефонов и карточек записей на русском."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from html import escape

import config
from db import Booking

MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря"]
WEEKDAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
WEEKDAYS_FULL = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

NAME_RE = re.compile(r"[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё\- ]{1,39}")


def price(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


def duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    parts = ([f"{h} ч"] if h else []) + ([f"{m} мин"] if m else [])
    return " ".join(parts)


def date_long(d: date) -> str:
    """«4 декабря, пятница»"""
    return f"{d.day} {MONTHS_GEN[d.month - 1]}, {WEEKDAYS_FULL[d.weekday()]}"


def date_button(d: date, today: date) -> str:
    """Подпись кнопки дня: «Сегодня», «Завтра» или «Пт, 4 дек»."""
    if d == today:
        return "Сегодня"
    if d == today + timedelta(days=1):
        return "Завтра"
    return f"{WEEKDAYS_SHORT[d.weekday()]}, {d.day} {MONTHS_GEN[d.month - 1][:3]}"


def relative_day(d: date, today: date) -> str:
    if d == today:
        return "сегодня"
    if d == today + timedelta(days=1):
        return "завтра"
    return date_long(d)


def normalize_phone(raw: str) -> str | None:
    """Приводит российский номер к виду +7 (900) 123-45-67. Возвращает None, если это не номер."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    if len(digits) != 10:
        return None
    return f"+7 ({digits[:3]}) {digits[3:6]}-{digits[6:8]}-{digits[8:]}"


def service_title(service_id: str) -> str:
    s = config.SERVICES_BY_ID.get(service_id)
    return s.title if s else service_id


def master_name(master_id: str) -> str:
    m = config.MASTERS_BY_ID.get(master_id)
    return m.name if m else master_id


def summary(service: config.Service, master_id: str, start: datetime, name: str, phone: str) -> str:
    end = start + timedelta(minutes=service.duration)
    return (
        f"💈 <b>{escape(service.title)}</b> · {price(service.price)}\n"
        f"👤 Мастер: {escape(master_name(master_id))}\n"
        f"📅 {date_long(start.date())}\n"
        f"🕐 {start:%H:%M}–{end:%H:%M}\n"
        f"🙋 {escape(name)}, {escape(phone)}"
    )


def booking_card(b: Booking, *, with_client: bool = False) -> str:
    s = config.SERVICES_BY_ID.get(b.service_id)
    lines = [
        f"💈 <b>{escape(service_title(b.service_id))}</b>" + (f" · {price(s.price)}" if s else ""),
        f"👤 Мастер: {escape(master_name(b.master_id))}",
        f"📅 {date_long(b.start.date())}",
        f"🕐 {b.start:%H:%M}–{b.end:%H:%M}",
    ]
    if with_client:
        lines.append(f"🙋 {escape(b.client_name)}, {escape(b.phone)}")
    return "\n".join(lines)


def prices_text() -> str:
    lines = [f"<b>Услуги и цены</b> · {escape(config.BUSINESS_NAME)}\n"]
    for s in config.SERVICES:
        lines.append(f"• {escape(s.title)} — <b>{price(s.price)}</b> · {duration(s.duration)}")
    lines.append("\nЗаписаться: кнопка «📅 Записаться» или /book")
    return "\n".join(lines)


def contacts_text() -> str:
    return (
        f"<b>{escape(config.BUSINESS_NAME)}</b>\n\n"
        f"📍 {escape(config.BUSINESS_ADDRESS)}\n"
        f"🕐 {escape(config.WORK_HOURS_TEXT)}\n"
        f"📞 {escape(config.BUSINESS_PHONE)}"
    )
