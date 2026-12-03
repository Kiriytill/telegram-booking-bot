"""Пошаговая запись: услуга → мастер → день → время → имя → телефон → подтверждение."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import clock
import config
import keyboards as kb
from db import Database
from notify import edit, notify_admins
from slots import bookable_days, free_slots
from texts import NAME_RE, booking_card, date_long, normalize_phone, summary

router = Router(name="booking")


class Booking(StatesGroup):
    service = State()
    master = State()
    day = State()
    time = State()
    name = State()
    phone = State()
    confirm = State()


ANY_BOOKING_STATE = StateFilter(*Booking.__all_states__)
NOT_MENU = ~F.text.in_(kb.MENU_BUTTONS)


# ---------- Экраны ----------
def services_view() -> tuple[str, InlineKeyboardMarkup]:
    return "<b>Шаг 1 из 4.</b> Выберите услугу:", kb.services()


def masters_view(service_id: str) -> tuple[str, InlineKeyboardMarkup]:
    s = config.SERVICES_BY_ID[service_id]
    return f"Услуга: <b>{s.title}</b>\n\n<b>Шаг 2 из 4.</b> Выберите мастера:", kb.masters()


def available_days(db: Database, service_id: str, master_id: str, now: datetime) -> list[date]:
    duration = config.SERVICES_BY_ID[service_id].duration
    return [d for d in bookable_days(now) if free_slots(d, duration, db.busy_intervals(master_id, d), now)]


def day_slots(db: Database, service_id: str, master_id: str, day: date, now: datetime) -> list[datetime]:
    duration = config.SERVICES_BY_ID[service_id].duration
    return free_slots(day, duration, db.busy_intervals(master_id, day), now)


def choice_header(data: dict, day: date | None = None) -> str:
    s = config.SERVICES_BY_ID[data["service_id"]]
    m = config.MASTERS_BY_ID[data["master_id"]]
    lines = [f"Услуга: <b>{s.title}</b>", f"Мастер: <b>{m.name}</b>"]
    if day:
        lines.append(f"День: <b>{date_long(day)}</b>")
    return "\n".join(lines)


def days_text(data: dict) -> str:
    return choice_header(data) + "\n\n<b>Шаг 3 из 4.</b> Выберите день:"


def times_text(data: dict, day: date) -> str:
    return choice_header(data, day) + "\n\n<b>Шаг 4 из 4.</b> Выберите время:"


def confirm_text(data: dict) -> str:
    service = config.SERVICES_BY_ID[data["service_id"]]
    start = datetime.fromisoformat(data["start"])
    return "<b>Проверьте запись:</b>\n\n" + summary(service, data["master_id"], start, data["name"], data["phone"])


async def show_days(cb: CallbackQuery, state: FSMContext, db: Database, prefix: str = "") -> bool:
    data = await state.get_data()
    now = clock.now()
    days = available_days(db, data["service_id"], data["master_id"], now)
    if not days:
        return False
    await state.set_state(Booking.day)
    await edit(cb, prefix + days_text(data), kb.days(days, now.date()))
    return True


async def show_times(cb: CallbackQuery, state: FSMContext, db: Database, day: date, prefix: str = "") -> bool:
    data = await state.get_data()
    slots = day_slots(db, data["service_id"], data["master_id"], day, clock.now())
    if not slots:
        return False
    await state.update_data(day=day.isoformat())
    await state.set_state(Booking.time)
    await edit(cb, prefix + times_text(data, day), kb.times(slots))
    return True


# ---------- Начало и отмена ----------
@router.message(Command("book"))
@router.message(F.text == kb.BTN_BOOK)
async def start_booking(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    active = db.upcoming_for_user(message.from_user.id, clock.now())
    if len(active) >= config.MAX_ACTIVE_PER_USER:
        await message.answer(
            f"У вас уже {len(active)} предстоящие записи — это максимум. "
            "Посмотреть или отменить их можно в разделе «🗂 Мои записи».",
            reply_markup=kb.main_menu(),
        )
        return
    await state.set_state(Booking.service)
    text, markup = services_view()
    await message.answer(text, reply_markup=markup)


@router.message(F.text == kb.BTN_CANCEL)
async def cancel_by_text(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Запись отменена. Возвращайтесь, когда будет удобно 🙂", reply_markup=kb.main_menu())


@router.callback_query(ANY_BOOKING_STATE, kb.NavCb.filter())
async def navigate(cb: CallbackQuery, callback_data: kb.NavCb, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    to = callback_data.to
    if to == "cancel":
        await state.clear()
        await edit(cb, "Запись отменена. Возвращайтесь, когда будет удобно 🙂")
    elif to == "services":
        await state.set_state(Booking.service)
        await edit(cb, *services_view())
    elif to == "masters" and "service_id" in data:
        await state.set_state(Booking.master)
        await edit(cb, *masters_view(data["service_id"]))
    elif to == "days" and "master_id" in data:
        if not await show_days(cb, state, db):
            await cb.answer("У мастера нет свободного времени в ближайшие дни", show_alert=True)
            return
    elif to == "times" and "day" in data:
        if not await show_times(cb, state, db, date.fromisoformat(data["day"])):
            await show_days(cb, state, db, "На этот день время закончилось.\n\n")
    await cb.answer()


# ---------- Шаги ----------
@router.callback_query(Booking.service, kb.ServiceCb.filter())
async def on_service(cb: CallbackQuery, callback_data: kb.ServiceCb, state: FSMContext) -> None:
    if callback_data.id not in config.SERVICES_BY_ID:
        await cb.answer("Эта услуга больше недоступна", show_alert=True)
        return
    await state.update_data(service_id=callback_data.id)
    await state.set_state(Booking.master)
    await edit(cb, *masters_view(callback_data.id))
    await cb.answer()


@router.callback_query(Booking.master, kb.MasterCb.filter())
async def on_master(cb: CallbackQuery, callback_data: kb.MasterCb, state: FSMContext, db: Database) -> None:
    if callback_data.id not in config.MASTERS_BY_ID:
        await cb.answer("Этот мастер больше не принимает", show_alert=True)
        return
    await state.update_data(master_id=callback_data.id)
    if not await show_days(cb, state, db):
        await cb.answer("У этого мастера нет свободного времени в ближайшие две недели. Выберите другого.", show_alert=True)
        return
    await cb.answer()


@router.callback_query(Booking.day, kb.DayCb.filter())
async def on_day(cb: CallbackQuery, callback_data: kb.DayCb, state: FSMContext, db: Database) -> None:
    day = datetime.strptime(callback_data.d, "%Y%m%d").date()
    if not await show_times(cb, state, db, day):
        await cb.answer("На этот день свободного времени уже нет", show_alert=True)
        await show_days(cb, state, db)
        return
    await cb.answer()


@router.callback_query(Booking.time, kb.TimeCb.filter())
async def on_time(cb: CallbackQuery, callback_data: kb.TimeCb, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    day = date.fromisoformat(data["day"])
    start = datetime.combine(day, datetime.strptime(callback_data.t, "%H%M").time())
    if start not in day_slots(db, data["service_id"], data["master_id"], day, clock.now()):
        await cb.answer("Это время только что заняли — выберите другое", show_alert=True)
        await show_times(cb, state, db, day) or await show_days(cb, state, db)
        return

    await state.update_data(start=start.isoformat())
    client = db.get_client(cb.from_user.id)
    if client:  # постоянный клиент — имя и телефон уже знаем
        data = await state.update_data(name=client.name, phone=client.phone)
        await state.set_state(Booking.confirm)
        await edit(cb, confirm_text(data), kb.confirm())
    else:
        await state.set_state(Booking.name)
        await edit(cb, f"Время: <b>{start:%H:%M}</b>, {date_long(day)} ✅")
        await cb.message.answer("Как к вам обращаться? Напишите имя.", reply_markup=kb.cancel_only())
    await cb.answer()


@router.message(Booking.name, F.text, NOT_MENU)
async def on_name(message: Message, state: FSMContext) -> None:
    name = " ".join(message.text.split())
    if not NAME_RE.fullmatch(name):
        await message.answer("Пожалуйста, напишите имя буквами — от 2 до 40 символов.")
        return
    await state.update_data(name=name)
    await state.set_state(Booking.phone)
    await message.answer(
        f"Приятно познакомиться, {name}!\n\n"
        "Отправьте номер телефона кнопкой ниже или напишите его, например: +7 900 123-45-67",
        reply_markup=kb.contact_request(),
    )


@router.message(Booking.name)
async def on_name_invalid(message: Message) -> None:
    await message.answer("Напишите, пожалуйста, имя текстом.")


@router.message(Booking.phone, F.contact)
async def on_contact(message: Message, state: FSMContext, db: Database) -> None:
    contact = message.contact
    if contact.user_id and contact.user_id != message.from_user.id:
        await message.answer("Пожалуйста, отправьте свой номер — кнопкой «📱 Отправить номер».")
        return
    await save_phone(message, state, db, contact.phone_number)


@router.message(Booking.phone, F.text, NOT_MENU)
async def on_phone_text(message: Message, state: FSMContext, db: Database) -> None:
    await save_phone(message, state, db, message.text)


@router.message(Booking.phone)
async def on_phone_invalid(message: Message) -> None:
    await message.answer("Отправьте номер кнопкой «📱 Отправить номер» или напишите его текстом.")


async def save_phone(message: Message, state: FSMContext, db: Database, raw: str) -> None:
    phone = normalize_phone(raw)
    if not phone:
        await message.answer("Не похоже на российский номер. Пример: +7 900 123-45-67")
        return
    data = await state.update_data(phone=phone)
    db.save_client(message.from_user.id, data["name"], phone)
    await state.set_state(Booking.confirm)
    await message.answer("Спасибо, номер сохранён 👍", reply_markup=kb.main_menu())
    await message.answer(confirm_text(data), reply_markup=kb.confirm())


@router.callback_query(Booking.confirm, kb.ConfirmCb.filter(F.action == "edit"))
async def on_edit_contacts(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Booking.name)
    await edit(cb, "Изменим данные ✏️")
    await cb.message.answer("Как к вам обращаться? Напишите имя.", reply_markup=kb.cancel_only())
    await cb.answer()


@router.callback_query(Booking.confirm, kb.ConfirmCb.filter(F.action == "ok"))
async def on_confirm(cb: CallbackQuery, state: FSMContext, db: Database, bot: Bot) -> None:
    data = await state.get_data()
    service = config.SERVICES_BY_ID[data["service_id"]]
    start = datetime.fromisoformat(data["start"])
    now = clock.now()

    booking = None
    if start >= now + timedelta(minutes=config.MIN_LEAD_MIN):
        booking = db.create_booking(
            user_id=cb.from_user.id,
            client_name=data["name"],
            phone=data["phone"],
            service=service,
            master_id=data["master_id"],
            start=start,
            created_at=now,
        )
    if booking is None:
        await cb.answer("Это время уже недоступно", show_alert=True)
        prefix = "😔 Это время только что заняли. Выберите другое:\n\n"
        if not await show_times(cb, state, db, start.date(), prefix):
            await show_days(cb, state, db, prefix)
        return

    await state.clear()
    await edit(
        cb,
        "✅ <b>Вы записаны!</b>\n\n"
        f"{booking_card(booking)}\n\n"
        "Напомним о визите за день и за 2 часа. "
        "Посмотреть или отменить запись — в разделе «🗂 Мои записи».",
    )
    await notify_admins(
        bot,
        f"🆕 <b>Новая запись №{booking.id}</b>\n\n{booking_card(booking, with_client=True)}",
        kb.admin_booking_actions(booking.id),
    )
    await cb.answer("Готово!")


# ---------- Устаревшие кнопки ----------
@router.callback_query(kb.ServiceCb.filter())
@router.callback_query(kb.MasterCb.filter())
@router.callback_query(kb.DayCb.filter())
@router.callback_query(kb.TimeCb.filter())
@router.callback_query(kb.ConfirmCb.filter())
@router.callback_query(kb.NavCb.filter())
async def stale_button(cb: CallbackQuery) -> None:
    await cb.answer("Это меню устарело. Нажмите «📅 Записаться», чтобы начать заново.", show_alert=True)
