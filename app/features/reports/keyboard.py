from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.core import CANCEL_EMOJI_ID, CONFIRM_EMOJI_ID, Button

from .schemas import ReportCard, ReportDecision, ReportReason, ReportReasonChoice, ReportStatus


def reason_keyboard(post_id: int) -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup(
		inline_keyboard=[
			[
				InlineKeyboardButton(
					text=reason.label, callback_data=ReportReasonChoice(post_id=post_id, reason=reason).pack()
				)
			]
			for reason in ReportReason
		]
	)


def report_keyboard(card: ReportCard, premium_emoji: bool) -> InlineKeyboardMarkup:
	rows = [[InlineKeyboardButton(text="Открыть пост", url=card.post_url, style="primary")]]

	if card.status == ReportStatus.PENDING:
		accept = ReportDecision(report_id=card.id, accept=True).pack()
		dismiss = ReportDecision(report_id=card.id, accept=False).pack()
		rows.append(
			[
				Button("Подтвердить", "success", CONFIRM_EMOJI_ID).inline(accept, premium_emoji),
				Button("Отклонить", "danger", CANCEL_EMOJI_ID).inline(dismiss, premium_emoji),
			]
		)

	return InlineKeyboardMarkup(inline_keyboard=rows)
