"""Сквозной тест: настоящий Dispatcher и обработчики, но без сети.

Запросы к Telegram перехватывает FakeSession и складывает в список,
поэтому можно проверить, что и кому бот ответил.
"""
import asyncio
import itertools
from datetime import datetime

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Chat, Message, User

import clock
import keyboards as kb
from bot import build_dispatcher
from db import Database
from reminders import send_due_reminders

NOW = datetime(2026, 12, 2, 12, 0)
ADMIN = 999
_ids = itertools.count(1)


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        name = type(method).__name__
        if name == "SendMessage":
            return Message(
                message_id=next(_ids), date=datetime.now(), text=method.text,
                chat=Chat(id=method.chat_id, type="private"),
            ).as_(bot)
        if name == "GetMe":
            return User(id=1, is_bot=True, first_name="Bot", username="test_bot")
        return True

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        yield b""

    async def close(self):
        pass

    # --- помощники для проверок ---
    def texts(self, chat_id=None):
        return [
            c.text for c in self.calls
            if type(c).__name__ in ("SendMessage", "EditMessageText")
            and (chat_id is None or c.chat_id == chat_id)
        ]

    def last_markup(self):
        for c in reversed(self.calls):
            if getattr(c, "reply_markup", None) is not None:
                return c.reply_markup
        return None


def user(uid):
    return {"id": uid, "is_bot": False, "first_name": "Иван"}


def msg(uid, text=None, contact=None):
    m = {"message_id": next(_ids), "date": 1764666000, "chat": {"id": uid, "type": "private"}, "from": user(uid)}
    if text is not None:
        m["text"] = text
    if contact is not None:
        m["contact"] = contact
    return {"update_id": next(_ids), "message": m}


def cb(uid, data):
    return {
        "update_id": next(_ids),
        "callback_query": {
            "id": str(next(_ids)), "from": user(uid), "chat_instance": "ci", "data": data,
            "message": {
                "message_id": 500, "date": 1764666000, "text": "…",
                "chat": {"id": uid, "type": "private"},
                "from": {"id": 1, "is_bot": True, "first_name": "Bot"},
            },
        },
    }


_dp = None


@pytest.fixture
def env(monkeypatch):
    global _dp
    monkeypatch.setattr(clock, "now", lambda: NOW)
    session = FakeSession()
    bot = Bot("123456:TEST", session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    db = Database(":memory:")
    # Диспетчер один на все тесты (роутеры подключаются один раз), а база и состояния — свежие
    if _dp is None:
        _dp = build_dispatcher(db)
    dp = _dp
    dp["db"] = db
    dp.fsm.storage = MemoryStorage()

    def feed(update):
        asyncio.run(dp.feed_raw_update(bot, update))

    return bot, session, db, feed


def book(feed, uid, *, time="1500", contact=True):
    feed(msg(uid, kb.BTN_BOOK))
    feed(cb(uid, kb.ServiceCb(id="cut").pack()))
    feed(cb(uid, kb.MasterCb(id="alexey").pack()))
    feed(cb(uid, kb.DayCb(d="20261203").pack()))
    feed(cb(uid, kb.TimeCb(t=time).pack()))
    if contact:
        feed(msg(uid, "Иван"))
        feed(msg(uid, contact={"phone_number": "79001234567", "first_name": "Иван", "user_id": uid}))
    feed(cb(uid, kb.ConfirmCb(action="ok").pack()))


def test_full_booking_flow_notifies_admin_and_saves(env):
    bot, session, db, feed = env
    feed(msg(10, "/start"))
    assert "Здравствуйте" in session.texts(10)[-1]

    feed(msg(10, kb.BTN_BOOK))
    assert "Шаг 1 из 4" in session.texts(10)[-1]
    feed(cb(10, kb.ServiceCb(id="cut").pack()))
    assert "Шаг 2 из 4" in session.texts(10)[-1]
    feed(cb(10, kb.MasterCb(id="alexey").pack()))
    assert "Шаг 3 из 4" in session.texts(10)[-1]
    first_day_button = session.last_markup().inline_keyboard[0][0].text
    assert first_day_button == "Сегодня"
    feed(cb(10, kb.DayCb(d="20261203").pack()))
    assert "Шаг 4 из 4" in session.texts(10)[-1]
    feed(cb(10, kb.TimeCb(t="1500").pack()))
    assert "Как к вам обращаться" in session.texts(10)[-1]
    feed(msg(10, "Иван"))
    assert "номер телефона" in session.texts(10)[-1]
    feed(msg(10, "123"))  # мусор вместо телефона
    assert "Не похоже" in session.texts(10)[-1]
    feed(msg(10, contact={"phone_number": "79001234567", "first_name": "Иван", "user_id": 10}))
    assert "Проверьте запись" in session.texts(10)[-1]
    assert "+7 (900) 123-45-67" in session.texts(10)[-1]
    feed(cb(10, kb.ConfirmCb(action="ok").pack()))
    assert "Вы записаны" in session.texts(10)[-1]

    admin_msgs = session.texts(ADMIN)
    assert admin_msgs and "Новая запись" in admin_msgs[-1] and "Иван" in admin_msgs[-1]
    [booking] = db.upcoming_for_user(10, NOW)
    assert booking.start == datetime(2026, 12, 3, 15, 0)


def test_returning_client_skips_contacts_and_taken_slot_is_refused(env):
    bot, session, db, feed = env
    # Гонка: оба клиента дошли до подтверждения одного и того же времени
    for uid in (10, 20):
        feed(msg(uid, kb.BTN_BOOK))
        feed(cb(uid, kb.ServiceCb(id="cut").pack()))
        feed(cb(uid, kb.MasterCb(id="alexey").pack()))
        feed(cb(uid, kb.DayCb(d="20261203").pack()))
        feed(cb(uid, kb.TimeCb(t="1500").pack()))
        feed(msg(uid, "Иван"))
        feed(msg(uid, "+7 900 123-45-67"))
        assert "Проверьте запись" in session.texts(uid)[-1]
    feed(cb(10, kb.ConfirmCb(action="ok").pack()))
    assert "Вы записаны" in session.texts(10)[-1]
    feed(cb(20, kb.ConfirmCb(action="ok").pack()))
    assert "только что заняли" in session.texts(20)[-1]
    assert "15:00" not in [b.text for row in session.last_markup().inline_keyboard for b in row]
    assert db.upcoming_for_user(20, NOW) == []

    # Устаревшая кнопка выбора времени после выхода из сценария
    feed(msg(20, kb.BTN_MY))
    feed(cb(20, kb.TimeCb(t="1600").pack()))
    assert "устарело" in session.calls[-1].text

    # постоянный клиент: имя и телефон не спрашиваем
    feed(msg(10, kb.BTN_BOOK))
    feed(cb(10, kb.ServiceCb(id="beard").pack()))
    feed(cb(10, kb.MasterCb(id="dmitry").pack()))
    feed(cb(10, kb.DayCb(d="20261204").pack()))
    feed(cb(10, kb.TimeCb(t="1100").pack()))
    assert "Проверьте запись" in session.texts(10)[-1]


def test_menu_button_works_in_the_middle_of_booking(env):
    bot, session, db, feed = env
    book(feed, 10)
    feed(msg(30, kb.BTN_BOOK))
    feed(cb(30, kb.ServiceCb(id="cut").pack()))
    feed(cb(30, kb.MasterCb(id="alexey").pack()))
    feed(cb(30, kb.DayCb(d="20261203").pack()))
    feed(cb(30, kb.TimeCb(t="1700").pack()))
    feed(msg(30, kb.BTN_PRICES))  # не должно сохраниться как имя
    assert "Услуги и цены" in session.texts(30)[-1]


def test_cancel_own_booking_and_admin_cancel(env):
    bot, session, db, feed = env
    book(feed, 10)
    [b] = db.upcoming_for_user(10, NOW)

    feed(msg(10, kb.BTN_MY))
    assert "Ваши записи" in session.texts(10)[-1]
    feed(cb(10, kb.MyCb(id=b.id, step="ask").pack()))
    assert "Отменить запись?" in session.texts(10)[-1]
    # чужой пользователь не может отменить
    feed(cb(77, kb.MyCb(id=b.id, step="yes").pack()))
    assert db.get(b.id).status == "active"
    feed(cb(10, kb.MyCb(id=b.id, step="yes").pack()))
    assert db.get(b.id).status == "cancelled"
    assert "Клиент отменил" in session.texts(ADMIN)[-1]

    # администратор отменяет другую запись — клиент получает уведомление
    book(feed, 10, time="1800")
    [b2] = db.upcoming_for_user(10, NOW)
    feed(msg(ADMIN, "/admin"))
    assert "Панель администратора" in session.texts(ADMIN)[-1]
    feed(cb(ADMIN, kb.AdminViewCb(view="tomorrow").pack()))
    assert "Записи на завтра" in session.texts(ADMIN)[-1]
    feed(cb(ADMIN, kb.AdminCancelCb(id=b2.id, step="yes").pack()))
    assert db.get(b2.id).status == "cancelled"
    assert "Ваша запись отменена" in session.texts(10)[-1]

    # обычный пользователь не попадает в админку
    feed(msg(10, "/admin"))
    assert "Панель администратора" not in session.texts(10)[-1]


def test_reminder_is_sent_once(env, monkeypatch):
    bot, session, db, feed = env
    book(feed, 10)  # завтра в 15:00
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 2, 16, 0))  # за 23 часа
    assert asyncio.run(send_due_reminders(bot, db)) == 1
    assert "Напоминаем о записи завтра в 15:00" in session.texts(10)[-1]
    assert asyncio.run(send_due_reminders(bot, db)) == 0
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 3, 13, 30))  # за 1,5 часа
    assert asyncio.run(send_due_reminders(bot, db)) == 1
    assert "сегодня в 15:00" in session.texts(10)[-1]
