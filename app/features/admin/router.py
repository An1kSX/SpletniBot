import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.core import Settings, reply_keyboard
from app.features.accounts import ADMIN_PANEL, CANCEL, Account, AccountService, Role, main_keyboard
from app.features.posts import PostService, compose_text, utf16_length

from .keyboard import (
	BAN,
	BANNED,
	CHANGE_NICKNAME,
	DEMOTE,
	DISABLE,
	ENABLE,
	MAIN_MENU,
	NEXT,
	PREVIOUS,
	PROMOTE,
	UNBAN,
	advanced_keyboard,
	panel_keyboard,
)
from .repository import AdminRepository
from .schemas import AdminPanel
from .service import BroadcastService

private_router = Router(name="admin")
group_router = Router(name="admin_groups")
logger = logging.getLogger(__name__)

ACTION_BUTTONS = {
	BAN: AdminPanel.ban,
	UNBAN: AdminPanel.unban,
	PROMOTE: AdminPanel.promote,
	DEMOTE: AdminPanel.demote,
	CHANGE_NICKNAME: AdminPanel.nickname,
}
ACTIONS = {label: state for button, state in ACTION_BUTTONS.items() for label in button.labels}
ACTION_STATES = StateFilter(*ACTION_BUTTONS.values())
ROLE_STATES = {AdminPanel.promote.state, AdminPanel.demote.state}


def parse_positive_id(text: str) -> int | None:
	value = text.strip()
	if not value.isascii() or not value.isdecimal() or len(value) > 19:
		return None

	number = int(value)
	return number if 0 < number < 2**63 - 1 else None


async def show_panel(message: Message, state: FSMContext, accounts: AccountService) -> None:
	await state.set_state(AdminPanel.main)
	working = await accounts.repository.working()

	await message.answer(
		"Панель администратора", reply_markup=panel_keyboard(working, accounts.settings.telegram_premium_emoji)
	)


@private_router.message(StateFilter(None), F.text.in_(ADMIN_PANEL.labels))
@private_router.message(Command("admin"))
@private_router.message(AdminPanel.advanced, F.text.in_(PREVIOUS.labels))
async def open_panel(message: Message, state: FSMContext, account: Account, accounts: AccountService) -> None:
	if account.role.is_admin:
		await show_panel(message, state, accounts)
	else:
		await message.answer("Панель доступна администраторам")


@private_router.message(AdminPanel.main, F.text.in_(NEXT.labels))
async def advanced_panel(message: Message, state: FSMContext, account: Account, settings: Settings) -> None:
	if not account.role.is_admin:
		return

	await state.set_state(AdminPanel.advanced)
	await message.answer(
		"Действия с аккаунтами", reply_markup=advanced_keyboard(account.role, settings.telegram_premium_emoji)
	)


@private_router.message(StateFilter(AdminPanel), F.text.in_(MAIN_MENU.labels))
async def leave_panel(message: Message, state: FSMContext, account: Account, settings: Settings) -> None:
	await state.clear()
	await message.answer("Главное меню", reply_markup=main_keyboard(account.role, settings.telegram_premium_emoji))


@private_router.message(AdminPanel.main, F.text.in_(ENABLE.labels | DISABLE.labels))
async def toggle(
	message: Message, state: FSMContext, account: Account, accounts: AccountService, admin: AdminRepository
) -> None:
	if not account.role.is_admin:
		return

	working = message.text in ENABLE.labels
	await admin.set_working(working)

	await message.answer("Бот включён" if working else "Бот выключен")
	await show_panel(message, state, accounts)


@private_router.message(AdminPanel.main, F.text == BANNED.text)
async def list_bans(message: Message, account: Account, admin: AdminRepository) -> None:
	if not account.role.is_admin:
		return

	ids = await admin.banned_ids()
	if not ids:
		await message.answer("Заблокированных пользователей нет")

	for offset in range(0, len(ids), 150):
		await message.answer("Заблокированные пользователи\n\n" + ", ".join(map(str, ids[offset : offset + 150])))


@private_router.message(AdminPanel.main, F.text.in_(BAN.labels | UNBAN.labels))
@private_router.message(AdminPanel.advanced, F.text.in_(PROMOTE.labels | DEMOTE.labels | CHANGE_NICKNAME.labels))
async def choose_account(message: Message, state: FSMContext, account: Account, settings: Settings) -> None:
	if not account.role.is_admin:
		return

	selected = ACTIONS[message.text]
	if selected.state in ROLE_STATES and account.role != Role.SUPERADMIN:
		await message.answer("Эта операция доступна суперадминистраторам")
		return

	await state.set_state(selected)
	prompt = (
		"Введите ID пользователя и новый никнейм через пробел"
		if selected == AdminPanel.nickname
		else ("Введите ID пользователя")
	)
	await message.answer(prompt, reply_markup=reply_keyboard((CANCEL,), premium_emoji=settings.telegram_premium_emoji))


@private_router.message(ACTION_STATES, F.text)
async def change_account(
	message: Message,
	state: FSMContext,
	account: Account,
	accounts: AccountService,
	settings: Settings,
	admin: AdminRepository,
) -> None:
	action = await state.get_state()
	if not account.role.is_admin or (action in ROLE_STATES and account.role != Role.SUPERADMIN):
		await leave_panel(message, state, account, settings)
		return

	parts = message.text.strip().split(maxsplit=1)
	user_id = parse_positive_id(parts[0]) if parts else None
	if user_id is None or (action != AdminPanel.nickname.state and len(parts) != 1):
		await message.answer("Введите корректный ID пользователя")
		return

	if action == AdminPanel.nickname.state:
		if len(parts) != 2:
			await message.answer("Введите ID пользователя и новый никнейм через пробел")
			return

		error = await accounts.change_nickname(user_id, parts[1], user_only=True)
		if error:
			await message.answer(error)
			return
		changed = True
	elif action == AdminPanel.ban.state:
		changed = user_id not in settings.superadmin_ids and await admin.ban(user_id)
	elif action == AdminPanel.unban.state:
		changed = await admin.unban(user_id)
	else:
		role = Role.ADMIN if action == AdminPanel.promote.state else Role.USER
		changed = user_id not in settings.superadmin_ids and await admin.change_role(user_id, role)

	if not changed:
		await message.answer("Операция недоступна для этого аккаунта")
		return

	await message.answer("Изменения сохранены")
	if action in ROLE_STATES or action == AdminPanel.nickname.state:
		try:
			await message.bot.send_message(
				user_id, "Администратор изменил ваш аккаунт. Нажмите /start, чтобы обновить меню"
			)
		except TelegramAPIError:
			logger.debug("Could not notify Telegram user %s of an account change", user_id)

	await show_panel(message, state, accounts)


@private_router.message(Command("pm"))
async def private_message(message: Message, command: CommandObject, account: Account, bot: Bot) -> None:
	if not account.role.is_admin:
		return

	parts = (command.args or "").split(maxsplit=1)
	user_id = parse_positive_id(parts[0]) if parts else None
	if user_id is None or len(parts) != 2:
		await message.answer("Формат /pm ID сообщение")
		return

	text, entities = compose_text(
		message.text, message.entities, remove=len(message.text) - len(parts[1]), prefix="Сообщение от админа:\n\n"
	)
	if utf16_length(text) > 4096:
		await message.answer("Сообщение слишком длинное")
		return

	try:
		await bot.send_message(user_id, text, entities=entities)
	except TelegramAPIError:
		await message.answer("Не удалось доставить сообщение")
		return

	await message.answer("Сообщение отправлено")


@private_router.message(StateFilter(None), F.text.regexp(r"^!нумерация(?:\s|$)"))
async def set_number(message: Message, account: Account, posts: PostService) -> None:
	if not account.role.is_admin:
		return

	number = parse_positive_id(message.text[len("!нумерация") :])
	if number is None:
		await message.answer("Формат !нумерация НОМЕР")
		return

	await posts.repository.set_number(number)
	await message.answer(f"Следующая публикация с нумерацией получит №{number}")


@private_router.message(Command("update"))
async def broadcast_update(message: Message, account: Account, bot: Bot, broadcast: BroadcastService) -> None:
	if account.role != Role.SUPERADMIN:
		return

	result = await broadcast.announce(bot)
	if result is None:
		await message.answer("Рассылка уже идёт")
		return

	sent, failed = result
	await message.answer(f"Рассылка завершена. Доставлено: {sent}. Не доставлено: {failed}")


def in_admin_group(message: Message, settings: Settings) -> bool:
	return message.chat.id == settings.admin_group_id


@group_router.message(in_admin_group, Command("find"))
@group_router.message(in_admin_group, F.text.regexp(r"^!найти(?:\s|$)"))
async def find_user(message: Message, accounts: AccountService, command: CommandObject | None = None) -> None:
	if message.from_user is None:
		return
	if not await accounts.can_moderate(message.from_user.id):
		return

	args = command.args if command else message.text[len("!найти") :]
	user_id = parse_positive_id(args or "")
	if user_id is None:
		await message.answer("Формат /find ID")
		return

	user = await accounts.repository.get(user_id)
	if user is None:
		await message.answer("Пользователь не найден")
		return
	await message.answer(
		f"ID: {user.id}\nИмя: {user.first_name}\n"
		f"Username: {'@' + user.username if user.username else '—'}\nНикнейм: {user.nickname or '—'}"
	)


@group_router.message(F.sender_chat.type == ChatType.CHANNEL)
async def remove_external_channel_message(message: Message, settings: Settings) -> None:
	if message.chat.id != settings.discussion_group_id or message.sender_chat.id == settings.spletni_channel_id:
		return

	try:
		await message.delete()
	except TelegramAPIError:
		logger.exception("Could not delete external channel post in Telegram chat %s", message.chat.id)
