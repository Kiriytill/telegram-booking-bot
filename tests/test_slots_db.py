from datetime import date, datetime

import config
from db import Database
from slots import bookable_days, free_slots
from texts import normalize_phone

NOW = datetime(2026, 12, 2, 12, 0)  # среда, полдень
CUT = config.SERVICES_BY_ID["cut"]  # 60 минут


def test_free_slots_respect_hours_lead_and_busy():
    day = NOW.date()
    busy = [(datetime(2026, 12, 2, 15, 0), datetime(2026, 12, 2, 16, 30))]
    slots = [t.strftime("%H:%M") for t in free_slots(day, 60, busy, NOW)]
    assert slots[0] == "13:00"  # не раньше чем через час от «сейчас»
    assert "14:00" in slots  # 14:00–15:00 ровно до занятого интервала
    assert "14:30" not in slots and "15:30" not in slots  # пересекаются с занятым
    assert "16:30" in slots  # сразу после занятого
    assert slots[-1] == "20:00"  # последняя часовая услуга заканчивается в 21:00


def test_days_off_and_horizon(monkeypatch):
    monkeypatch.setattr(config, "DAYS_OFF", frozenset({0}))  # понедельник выходной
    days = bookable_days(NOW)
    assert all(d.weekday() != 0 for d in days)
    assert free_slots(date(2026, 12, 7), 60, [], NOW) == []  # 7 декабря — понедельник


def test_booking_rejects_overlap_and_allows_other_master():
    db = Database(":memory:")
    start = datetime(2026, 12, 3, 15, 0)
    args = dict(client_name="Иван", phone="+7", service=CUT, created_at=NOW)
    first = db.create_booking(user_id=1, master_id="alexey", start=start, **args)
    assert first is not None and first.end == datetime(2026, 12, 3, 16, 0)
    assert db.create_booking(user_id=2, master_id="alexey", start=datetime(2026, 12, 3, 15, 30), **args) is None
    assert db.create_booking(user_id=2, master_id="dmitry", start=start, **args) is not None
    # после отмены время снова свободно
    assert db.cancel(first.id) is True
    assert db.cancel(first.id) is False
    assert db.create_booking(user_id=3, master_id="alexey", start=start, **args) is not None


def test_reminders_once_and_skip_already_passed():
    db = Database(":memory:")
    args = dict(user_id=1, client_name="Иван", phone="+7", service=CUT, master_id="alexey", created_at=NOW)
    far = db.create_booking(start=datetime(2026, 12, 5, 12, 0), **args)  # через 3 дня
    soon = db.create_booking(start=datetime(2026, 12, 2, 17, 0), **args)  # через 5 часов: «за сутки» уже прошло

    assert db.due_reminders(NOW) == []
    # за 23 часа до дальней записи — наступило напоминание «за сутки»
    due = db.due_reminders(datetime(2026, 12, 4, 13, 0))
    kinds = {b.id: k for b, k in due}
    assert kinds[far.id] == ["24h"]
    assert soon.id not in kinds  # эта запись к этому моменту уже в прошлом
    db.mark_reminded(far.id, ["24h"])
    assert far.id not in {b.id for b, _ in db.due_reminders(datetime(2026, 12, 4, 13, 1))}

    # для близкой записи «за сутки» не придёт, а «за 2 часа» — придёт
    due_soon = db.due_reminders(datetime(2026, 12, 2, 15, 30))
    assert [(b.id, k) for b, k in due_soon] == [(soon.id, ["2h"])]


def test_phone_normalization():
    assert normalize_phone("89001234567") == "+7 (900) 123-45-67"
    assert normalize_phone("+7 900 123-45-67") == "+7 (900) 123-45-67"
    assert normalize_phone("9001234567") == "+7 (900) 123-45-67"
    assert normalize_phone("12345") is None
