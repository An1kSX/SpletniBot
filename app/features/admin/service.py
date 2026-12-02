import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter

from app.features.accounts import Role, main_keyboard

from .repository import AdminRepository

logger = logging.getLogger(__name__)


class BroadcastService:
	def __init__(self, repository: AdminRepository, *, premium_emoji: bool = False):
		self.repository = repository
		self.premium_emoji = premium_emoji
		self.lock = asyncio.Lock()

	async def announce(self, bot: Bot) -> tuple[int, int] | None:
		if self.lock.locked():
			return None

		async with self.lock:
			user_ids = await self.repository.recipients()
			keyboard = main_keyboard(Role.USER, self.premium_emoji)
			sent = 0

			for user_id in user_ids:
				for attempt in range(2):
					try:
						await bot.send_message(user_id, "Бот обновлён", reply_markup=keyboard)
					except TelegramRetryAfter as error:
						await asyncio.sleep(error.retry_after)
						if attempt == 0:
							continue
					except TelegramAPIError:
						logger.debug("Broadcast could not be delivered to user %s", user_id)
					else:
						sent += 1
					break
				await asyncio.sleep(0.05)

			return sent, len(user_ids) - sent
