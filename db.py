"""Хранилище записей на SQLite.

Время хранится строками «ГГГГ-ММ-ДДTЧЧ:ММ» в часовом поясе бизнеса:
такие строки правильно сравниваются и сортируются прямо в SQL.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import config
from slots import Interval

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    user_id INTEGER PRIMARY KEY,
    name    TEXT NOT NULL,
    phone   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    client_name TEXT    NOT NULL,
    phone       TEXT    NOT NULL,
    service_id  TEXT    NOT NULL,
    master_id   TEXT    NOT NULL,
    start_at    TEXT    NOT NULL,
    end_at      TEXT    NOT NULL,
    status      TEXT    NOT NULL DEFAULT 'active',  -- active | cancelled
    created_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bookings_master_start ON bookings (master_id, start_at);
CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings (user_id, start_at);
CREATE TABLE IF NOT EXISTS reminders_sent (
    booking_id INTEGER NOT NULL,
    kind       TEXT    NOT NULL,
    PRIMARY KEY (booking_id, kind)
);
"""


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


@dataclass(frozen=True)
class Booking:
    id: int
    user_id: int
    client_name: str
    phone: str
    service_id: str
    master_id: str
    start: datetime
    end: datetime
    status: str
    created_at: datetime

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Booking:
        d = dict(row)
        d["start"] = datetime.fromisoformat(d.pop("start_at"))
        d["end"] = datetime.fromisoformat(d.pop("end_at"))
        d["created_at"] = datetime.fromisoformat(d["created_at"])
        return cls(**d)


@dataclass(frozen=True)
class Client:
    user_id: int
    name: str
    phone: str


class Database:
    def __init__(self, path: str = config.DB_PATH) -> None:
        # isolation_level=None — транзакции управляем сами (BEGIN IMMEDIATE ниже)
        self.conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # ---------- Клиенты ----------
    def get_client(self, user_id: int) -> Client | None:
        row = self.conn.execute("SELECT * FROM clients WHERE user_id = ?", (user_id,)).fetchone()
        return Client(**dict(row)) if row else None

    def save_client(self, user_id: int, name: str, phone: str) -> None:
        self.conn.execute(
            "INSERT INTO clients (user_id, name, phone) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET name = excluded.name, phone = excluded.phone",
            (user_id, name, phone),
        )

    # ---------- Записи ----------
    def create_booking(
        self,
        *,
        user_id: int,
        client_name: str,
        phone: str,
        service: config.Service,
        master_id: str,
        start: datetime,
        created_at: datetime,
    ) -> Booking | None:
        """Создаёт запись. Возвращает None, если время у мастера уже занято.

        Проверка и вставка идут в одной транзакции BEGIN IMMEDIATE, поэтому два
        клиента, нажавшие «Подтвердить» одновременно, не получат одно и то же время.
        """
        end = start + timedelta(minutes=service.duration)
        c = self.conn
        c.execute("BEGIN IMMEDIATE")
        try:
            clash = c.execute(
                "SELECT 1 FROM bookings WHERE master_id = ? AND status = 'active' "
                "AND start_at < ? AND end_at > ? LIMIT 1",
                (master_id, iso(end), iso(start)),
            ).fetchone()
            if clash:
                c.execute("ROLLBACK")
                return None
            cur = c.execute(
                "INSERT INTO bookings (user_id, client_name, phone, service_id, master_id, start_at, end_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (user_id, client_name, phone, service.id, master_id, iso(start), iso(end), iso(created_at)),
            )
            booking_id = cur.lastrowid
            # Напоминания, время которых уже наступило, не шлём: человек только что записался
            for kind, delta in config.REMINDERS.items():
                if start - created_at <= delta:
                    c.execute("INSERT INTO reminders_sent (booking_id, kind) VALUES (?, ?)", (booking_id, kind))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
        return self.get(booking_id)

    def get(self, booking_id: int) -> Booking | None:
        row = self.conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        return Booking.from_row(row) if row else None

    def cancel(self, booking_id: int) -> bool:
        cur = self.conn.execute(
            "UPDATE bookings SET status = 'cancelled' WHERE id = ? AND status = 'active'", (booking_id,)
        )
        return cur.rowcount == 1

    def busy_intervals(self, master_id: str, day: date) -> list[Interval]:
        day_start = datetime.combine(day, datetime.min.time())
        rows = self.conn.execute(
            "SELECT start_at, end_at FROM bookings WHERE master_id = ? AND status = 'active' "
            "AND start_at >= ? AND start_at < ?",
            (master_id, iso(day_start), iso(day_start + timedelta(days=1))),
        ).fetchall()
        return [(datetime.fromisoformat(r["start_at"]), datetime.fromisoformat(r["end_at"])) for r in rows]

    def upcoming_for_user(self, user_id: int, now: datetime) -> list[Booking]:
        rows = self.conn.execute(
            "SELECT * FROM bookings WHERE user_id = ? AND status = 'active' AND start_at > ? ORDER BY start_at",
            (user_id, iso(now)),
        ).fetchall()
        return [Booking.from_row(r) for r in rows]

    def bookings_between(self, start: datetime, end: datetime) -> list[Booking]:
        rows = self.conn.execute(
            "SELECT * FROM bookings WHERE status = 'active' AND start_at >= ? AND start_at < ? ORDER BY start_at, master_id",
            (iso(start), iso(end)),
        ).fetchall()
        return [Booking.from_row(r) for r in rows]

    # ---------- Напоминания ----------
    def due_reminders(self, now: datetime) -> list[tuple[Booking, list[str]]]:
        """Записи, о которых пора напомнить, и список видов напоминаний, которые наступили."""
        found: dict[int, tuple[Booking, list[str]]] = {}
        for kind, delta in config.REMINDERS.items():
            rows = self.conn.execute(
                "SELECT b.* FROM bookings b WHERE b.status = 'active' AND b.start_at > ? AND b.start_at <= ? "
                "AND NOT EXISTS (SELECT 1 FROM reminders_sent r WHERE r.booking_id = b.id AND r.kind = ?) "
                "ORDER BY b.start_at",
                (iso(now), iso(now + delta), kind),
            ).fetchall()
            for row in rows:
                booking = Booking.from_row(row)
                found.setdefault(booking.id, (booking, []))[1].append(kind)
        return list(found.values())

    def mark_reminded(self, booking_id: int, kinds: list[str]) -> None:
        self.conn.executemany(
            "INSERT OR IGNORE INTO reminders_sent (booking_id, kind) VALUES (?, ?)",
            [(booking_id, k) for k in kinds],
        )
