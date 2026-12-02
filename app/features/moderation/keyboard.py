from aiogram.types import InlineKeyboardMarkup

from app.core import CONFIRM_EMOJI_ID, DISLIKE_EMOJI_ID, Button

from .schemas import MediaDecision

REJECT = Button("Отклонить", "danger", DISLIKE_EMOJI_ID)
APPROVE = Button("Опубликовать", "success", CONFIRM_EMOJI_ID)


def moderation_keyboard(submission_id: int, premium_emoji: bool) -> InlineKeyboardMarkup:
	buttons = [
		button.inline(MediaDecision(submission_id=submission_id, approve=approve).pack(), premium_emoji)
		for button, approve in ((REJECT, False), (APPROVE, True))
	]
	return InlineKeyboardMarkup(inline_keyboard=[buttons])
