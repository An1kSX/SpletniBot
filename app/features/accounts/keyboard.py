from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

from app.core import CANCEL_EMOJI_ID, CONFIRM_EMOJI_ID, SETTINGS_EMOJI_ID, Button, reply_keyboard

from .schemas import Role

HELP = Button("Помощь", "primary", "5471921818392600919", "Помощь🆘")
RECOGNITION = Button("Признание", "primary", "5470092785094765546", "Признание❤️")
RULES = Button("Правила", emoji_id="5472410705929971383", fallback="Правила📝")
CHANGE_NICKNAME = Button("Сменить никнейм", emoji_id=SETTINGS_EMOJI_ID, fallback="Сменить никнейм⚙️")
CANCEL = Button("Отменить", "danger", CANCEL_EMOJI_ID, "Отменить🚫")
DELETE_NICKNAME = Button("Удалить никнейм", "danger", "5445267414562389170", "Удалить никнейм🗑")
NICKNAME_RULES = Button("Правила для никнеймов", emoji_id="5472410705929971383", fallback="Правила для никнеймов📝")
ADMIN_PANEL = Button("Админ-панель", "primary", SETTINGS_EMOJI_ID, "Админ-панель🛠")
REPORT = Button("Пожаловаться", emoji_id="5274099962655816924", fallback="Пожаловаться🚩")


def main_keyboard(role: Role, premium_emoji: bool = False) -> ReplyKeyboardMarkup:
	rows = [(HELP, RECOGNITION), (RULES, CHANGE_NICKNAME), (REPORT,)]
	if role.is_admin:
		rows.append((ADMIN_PANEL,))
	return reply_keyboard(*rows, premium_emoji=premium_emoji)


def rules_keyboard(premium_emoji: bool = False) -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup(
		inline_keyboard=[
			[
				Button("Принять", "success", CONFIRM_EMOJI_ID).inline("rules:accept", premium_emoji),
				Button("Отклонить", "danger", CANCEL_EMOJI_ID).inline("rules:decline", premium_emoji),
			]
		]
	)
