from dataclasses import dataclass
from typing import Literal

from aiogram.types import InlineKeyboardButton, KeyboardButton, ReplyKeyboardMarkup

type ButtonStyle = Literal["primary", "success", "danger"]

CONFIRM_EMOJI_ID = "5471971386610166394"
CANCEL_EMOJI_ID = "5465665476971471368"
DISLIKE_EMOJI_ID = "5472248313216510573"
SETTINGS_EMOJI_ID = "5472033358693280429"


@dataclass(frozen=True, slots=True)
class Button:
	text: str
	style: ButtonStyle | None = None
	emoji_id: str | None = None
	fallback: str | None = None

	@property
	def labels(self) -> set[str]:
		return {self.text, self.fallback} if self.fallback else {self.text}

	def _appearance(self, premium_emoji: bool) -> tuple[str, str | None]:
		if premium_emoji and self.emoji_id:
			return self.text, self.emoji_id
		return self.fallback or self.text, None

	def reply(self, premium_emoji: bool) -> KeyboardButton:
		text, emoji = self._appearance(premium_emoji)
		return KeyboardButton(text=text, style=self.style, icon_custom_emoji_id=emoji)

	def inline(self, callback_data: str, premium_emoji: bool) -> InlineKeyboardButton:
		text, emoji = self._appearance(premium_emoji)
		return InlineKeyboardButton(
			text=text, callback_data=callback_data, style=self.style, icon_custom_emoji_id=emoji
		)


def reply_keyboard(*rows: tuple[Button, ...], premium_emoji: bool = False) -> ReplyKeyboardMarkup:
	return ReplyKeyboardMarkup(
		keyboard=[[button.reply(premium_emoji) for button in row] for row in rows],
		resize_keyboard=True,
	)
