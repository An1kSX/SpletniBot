from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.dispatcher.flags import get_flag
from aiogram.types import CallbackQuery, Message, TelegramObject

from .keyboard import rules_keyboard
from .texts import rules_message


class AccountAccessMiddleware(BaseMiddleware):
	async def __call__(
		self,
		handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
		event: Message | CallbackQuery,
		data: dict[str, Any],
	) -> Any:
		if event.from_user is None:
			return

		accounts = data["accounts"]
		account, error = await accounts.access(event.from_user, data["bot"])
		if account is None:
			if isinstance(event, Message):
				await event.answer(error)
			else:
				await event.answer(error, show_alert=True)
			return

		if not account.accepted_rules and not get_flag(data, "allow_without_rules"):
			if isinstance(event, Message):
				premium_emoji = accounts.settings.telegram_premium_emoji
				await event.answer(
					**rules_message(premium_emoji).as_kwargs(), reply_markup=rules_keyboard(premium_emoji)
				)
			else:
				await event.answer("Сначала примите правила в /start", show_alert=True)
			return

		data["account"] = account
		return await handler(event, data)
