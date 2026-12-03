"""Текущее время в часовом поясе бизнеса.

Вынесено в отдельный модуль, чтобы в тестах можно было «остановить время».
Вызывайте как clock.now(), а не импортируйте функцию напрямую.
"""
from datetime import datetime

from config import TZ


def now() -> datetime:
    """Локальное время бизнеса без секунд и без tzinfo (так хранится в базе)."""
    return datetime.now(TZ).replace(tzinfo=None, second=0, microsecond=0)
