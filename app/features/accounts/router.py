from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, ChatMemberUpdated, Message, ReplyKeyboardRemove, Update

from app.core import Settings, reply_keyboard

from .keyboard import (
	CANCEL,
	CHANGE_NICKNAME,
	DELETE_NICKNAME,
	NICKNAME_RULES,
	RULES,
	main_keyboard,
	rules_keyboard,
)
from .schemas import Account
from .service import AccountService
from .texts import nickname_rules_message, rules_message

router = Router(name="accounts")
membership_router = Router(name="membership")


@membership_router.chat_member()
async def change_membership(event: ChatMemberUpdated, event_update: Update, bot: Bot, accounts: AccountService) -> None:
	await accounts.membership.apply_update(bot.id, event_update.update_id, event)


class Nickname(StatesGroup):
	edit = State()


@router.message(CommandStart(), flags={"allow_without_rules": True})
async def start(message: Message, state: FSMContext, account: Account, settings: Settings) -> None:
	await state.clear()

	premium_emoji = settings.telegram_premium_emoji
	if account.accepted_rules:
		await message.answer(
			"Привет! Отправь сообщение для публикации в Сплетнях",
			reply_markup=main_keyboard(account.role, premium_emoji),
		)
	else:
		await message.answer(**rules_message(premium_emoji).as_kwargs(), reply_markup=rules_keyboard(premium_emoji))


@router.message(Command("rules"), flags={"allow_without_rules": True})
@router.message(StateFilter(None), F.text.in_(RULES.labels), flags={"allow_without_rules": True})
async def rules(message: Message, account: Account, settings: Settings) -> None:
	premium_emoji = settings.telegram_premium_emoji
	await message.answer(
		**rules_message(premium_emoji).as_kwargs(),
		reply_markup=None if account.accepted_rules else rules_keyboard(premium_emoji),
	)


@router.callback_query(F.data.in_({"rules:accept", "rules:decline"}), flags={"allow_without_rules": True})
async def respond_to_rules(callback: CallbackQuery, account: Account, accounts: AccountService) -> None:
	if not isinstance(callback.message, Message):
		await callback.answer()
		return

	if callback.data == "rules:decline" and not account.accepted_rules:
		await callback.answer("Для доступа к боту нужно принять правила", show_alert=True)
		await callback.message.answer("Чтобы вернуться к правилам, нажмите /start", reply_markup=ReplyKeyboardRemove())
		return

	await accounts.repository.accept_rules(account.id)
	await callback.answer()
	await callback.message.edit_reply_markup()

	await callback.message.answer(
		"Правила приняты", reply_markup=main_keyboard(account.role, accounts.settings.telegram_premium_emoji)
	)


@router.message(Command("cancel"))
@router.message(F.text.in_(CANCEL.labels | {"Отмена"}))
async def cancel(message: Message, state: FSMContext, account: Account, settings: Settings) -> None:
	await state.clear()
	await message.answer("Главное меню", reply_markup=main_keyboard(account.role, settings.telegram_premium_emoji))


@router.message(StateFilter(None), F.text.in_(CHANGE_NICKNAME.labels | {"Смена никнейма"}))
async def edit_nickname(message: Message, state: FSMContext, account: Account, settings: Settings) -> None:
	await state.set_state(Nickname.edit)

	await message.answer(
		f"Текущий никнейм: {account.nickname or 'обычная нумерация'}.\nВведите новый никнейм",
		reply_markup=reply_keyboard(
			(DELETE_NICKNAME,), (NICKNAME_RULES,), (CANCEL,), premium_emoji=settings.telegram_premium_emoji
		),
	)


@router.message(Nickname.edit, F.text.in_(NICKNAME_RULES.labels))
async def nickname_rules(message: Message, settings: Settings) -> None:
	await message.answer(**nickname_rules_message(settings.telegram_premium_emoji).as_kwargs())


@router.message(Nickname.edit, F.text.in_(DELETE_NICKNAME.labels))
async def remove_nickname(message: Message, state: FSMContext, account: Account, accounts: AccountService) -> None:
	await accounts.repository.set_nickname(account.id, None)
	await state.clear()

	await message.answer(
		"Никнейм удалён. Публикации снова будут нумероваться",
		reply_markup=main_keyboard(account.role, accounts.settings.telegram_premium_emoji),
	)


@router.message(Nickname.edit, F.text)
async def save_nickname(message: Message, state: FSMContext, account: Account, accounts: AccountService) -> None:
	error = await accounts.change_nickname(account.id, message.text)
	if error:
		await message.answer(error)
		return

	await state.clear()
	await message.answer(
		"Никнейм обновлён", reply_markup=main_keyboard(account.role, accounts.settings.telegram_premium_emoji)
	)
