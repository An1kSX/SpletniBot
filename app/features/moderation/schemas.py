from aiogram.filters.callback_data import CallbackData


class MediaDecision(CallbackData, prefix="media"):
	submission_id: int
	approve: bool
