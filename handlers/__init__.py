from functools import cache

from aiogram import Router

from . import admin, booking, common, fallback, my_bookings


@cache
def build_router() -> Router:
    """Порядок важен: сначала админка и меню, в самом конце — ответ на непонятные сообщения.

    Роутер собирается один раз: в aiogram роутер можно подключить только к одному родителю.
    """
    root = Router(name="root")
    root.include_routers(admin.router, common.router, booking.router, my_bookings.router, fallback.router)
    return root
