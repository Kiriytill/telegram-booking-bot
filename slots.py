"""Расчёт свободного времени. Чистые функции без Telegram и базы — их легко тестировать."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import config

Interval = tuple[datetime, datetime]


def is_working_day(day: date) -> bool:
    return day.weekday() not in config.DAYS_OFF


def free_slots(day: date, duration_min: int, busy: list[Interval], now: datetime) -> list[datetime]:
    """Все времена начала, в которые услуга длительностью duration_min помещается в день.

    Учитывает рабочие часы, уже занятые интервалы мастера и минимальный запас
    времени до записи (нельзя записаться «на через 5 минут»).
    """
    if not is_working_day(day):
        return []

    start = datetime.combine(day, config.WORK_START)
    end = datetime.combine(day, config.WORK_END)
    step = timedelta(minutes=config.SLOT_STEP_MIN)
    duration = timedelta(minutes=duration_min)
    earliest = now + timedelta(minutes=config.MIN_LEAD_MIN)

    result: list[datetime] = []
    t = start
    while t + duration <= end:
        fits = all(t + duration <= b_start or t >= b_end for b_start, b_end in busy)
        if t >= earliest and fits:
            result.append(t)
        t += step
    return result


def bookable_days(now: datetime) -> list[date]:
    """Рабочие дни, на которые в принципе можно записаться (сегодня + N дней)."""
    today = now.date()
    days = (today + timedelta(days=i) for i in range(config.BOOK_DAYS_AHEAD))
    return [d for d in days if is_working_day(d)]
