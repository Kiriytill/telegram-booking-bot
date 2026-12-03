"""Настройки бота: данные бизнеса, услуги, мастера, график и переменные окружения.

Чтобы адаптировать бота под другого клиента, обычно достаточно поменять этот файл.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import time, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Service:
    id: str
    title: str
    price: int  # ₽
    duration: int  # минуты


@dataclass(frozen=True)
class Master:
    id: str
    name: str
    about: str


# ---------- Бизнес ----------
BUSINESS_NAME = "Барбершоп «Бритва»"
BUSINESS_ADDRESS = "ул. Садовая, 12, вход со двора"
BUSINESS_PHONE = "+7 (900) 000-00-00"
WORK_HOURS_TEXT = "Ежедневно с 10:00 до 21:00"

SERVICES: list[Service] = [
    Service("cut", "Мужская стрижка", 1500, 60),
    Service("cut_beard", "Стрижка + борода", 2200, 90),
    Service("beard", "Оформление бороды", 900, 30),
    Service("kids", "Детская стрижка", 1100, 45),
    Service("fade", "Стрижка машинкой", 900, 30),
]

MASTERS: list[Master] = [
    Master("alexey", "Алексей", "топ-барбер, 8 лет опыта"),
    Master("dmitry", "Дмитрий", "барбер, мастер классических стрижек"),
]

SERVICES_BY_ID = {s.id: s for s in SERVICES}
MASTERS_BY_ID = {m.id: m for m in MASTERS}

# ---------- График и правила записи ----------
WORK_START = time(10, 0)
WORK_END = time(21, 0)
DAYS_OFF: frozenset[int] = frozenset()  # 0 — понедельник, 6 — воскресенье
SLOT_STEP_MIN = 30  # шаг сетки времени
BOOK_DAYS_AHEAD = 14  # на сколько дней вперёд можно записаться
MIN_LEAD_MIN = 60  # минимум минут от текущего момента до записи
MAX_ACTIVE_PER_USER = 3  # защита от спама: не больше N будущих записей на человека

# Когда напоминать о визите (название → за сколько до начала)
REMINDERS: dict[str, timedelta] = {
    "24h": timedelta(hours=24),
    "2h": timedelta(hours=2),
}

# ---------- Окружение (.env) ----------
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS: frozenset[int] = frozenset(
    int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x
)
TZ = ZoneInfo(os.getenv("TIMEZONE", "Europe/Moscow"))
DB_PATH = os.getenv("DB_PATH", "bookings.sqlite3")
