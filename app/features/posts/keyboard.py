from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.core import DISLIKE_EMOJI_ID, Button

from .schemas import PostAction

DELETE = Button("Удалить", "danger", DISLIKE_EMOJI_ID)
BAN = Button("Забанить", "danger", "5472395523220579747")


def publication_keyboard(url: str | None, premium_emoji: bool) -> InlineKeyboardMarkup:
	ban = BAN.inline(PostAction(ban=True).pack(), premium_emoji)
	if url is None:
		return InlineKeyboardMarkup(inline_keyboard=[[ban]])

	delete = DELETE.inline(PostAction(ban=False).pack(), premium_emoji)
	return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть пост", url=url)], [delete, ban]])
