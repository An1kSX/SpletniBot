from aiogram.types import ReplyKeyboardMarkup

from app.core import CANCEL_EMOJI_ID, CONFIRM_EMOJI_ID, DISLIKE_EMOJI_ID, SETTINGS_EMOJI_ID, Button, reply_keyboard
from app.features.accounts import Role

BACK_EMOJI_ID = "5816895683256390576"

ENABLE = Button("Включить", "success", CONFIRM_EMOJI_ID, "Включить✅")
DISABLE = Button("Выключить", "danger", CANCEL_EMOJI_ID, "Выключить❌")
BANNED = Button("Забаненные🔒")
BAN = Button("Забанить", "danger", DISLIKE_EMOJI_ID, "Забанить🔪")
UNBAN = Button("Разбанить", "success", CONFIRM_EMOJI_ID, "Разбанить🎉")
MAIN_MENU = Button("В главное меню", emoji_id=BACK_EMOJI_ID, fallback="В главное меню🔙")
NEXT = Button("Следующая страница", "primary", "5348135170090213845", "Следующая страница➡️")
PREVIOUS = Button("Предыдущая страница", emoji_id=BACK_EMOJI_ID, fallback="Предыдущая страница⬅️")
PROMOTE = Button("Назначить Админа", "success", CONFIRM_EMOJI_ID, "Назначить Админа👤")
DEMOTE = Button("Снять Админа", "danger", DISLIKE_EMOJI_ID, "Снять Админа👋")
CHANGE_NICKNAME = Button("Сменить ник юзеру", "primary", SETTINGS_EMOJI_ID, "Сменить ник юзеру🖋")


def panel_keyboard(working: bool, premium_emoji: bool) -> ReplyKeyboardMarkup:
	return reply_keyboard(
		(DISABLE if working else ENABLE, BANNED), (BAN, UNBAN), (MAIN_MENU, NEXT), premium_emoji=premium_emoji
	)


def advanced_keyboard(role: Role, premium_emoji: bool) -> ReplyKeyboardMarkup:
	rows = [(CHANGE_NICKNAME,), (PREVIOUS, MAIN_MENU)]
	if role == Role.SUPERADMIN:
		rows.insert(0, (DEMOTE, PROMOTE))
	return reply_keyboard(*rows, premium_emoji=premium_emoji)
