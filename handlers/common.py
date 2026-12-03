"""Приветствие, цены, контакты, помощь."""
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

import config
import keyboards as kb
from texts import contacts_text, prices_text

router = Router(name="common")


@router.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    await state.clear()
    name = escape(message.from_user.first_name or "")
    await message.answer(
        f"Здравствуйте, {name}! 👋\n\n"
        f"Я бот <b>{escape(config.BUSINESS_NAME)}</b>. Помогу:\n"
        "• записаться к мастеру за минуту — без звонков;\n"
        "• посмотреть или отменить свои записи;\n"
        "• не забыть о визите — пришлю напоминание.\n\n"
        "Выберите действие в меню 👇",
        reply_markup=kb.main_menu(),
    )


@router.message(Command("prices"))
@router.message(F.text == kb.BTN_PRICES)
async def prices(message: Message) -> None:
    await message.answer(prices_text(), reply_markup=kb.main_menu())


@router.message(Command("contacts"))
@router.message(F.text == kb.BTN_CONTACTS)
async def contacts(message: Message) -> None:
    await message.answer(contacts_text(), reply_markup=kb.main_menu())


@router.message(Command("help"))
async def help_cmd(message: Message) -> None:
    await message.answer(
        "<b>Команды</b>\n"
        "/book — записаться\n"
        "/my — мои записи\n"
        "/prices — услуги и цены\n"
        "/contacts — адрес и телефон",
        reply_markup=kb.main_menu(),
    )
