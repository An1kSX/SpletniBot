import asyncio
import logging
from time import time

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatMember, ChatMemberUpdated
from redis.asyncio import Redis
from redis.exceptions import RedisError

from .repository import MEMBERSHIP_TTL, MembershipRepository
from .schemas import CachedMembership

FRESH_FOR = 5 * 60

logger = logging.getLogger(__name__)


def is_subscribed(member: ChatMember) -> bool:
	if member.status == ChatMemberStatus.RESTRICTED:
		return member.is_member
	return member.status not in {ChatMemberStatus.LEFT, ChatMemberStatus.KICKED}


class ChannelMembership:
	def __init__(self, redis: Redis, channel_id: int):
		self.repository = MembershipRepository(redis)
		self.channel_id = channel_id
		self._checks: dict[str, asyncio.Task[bool | None]] = {}

	def _key(self, bot_id: int, user_id: int) -> str:
		return f"spletni:{bot_id}:membership:{self.channel_id}:{user_id}"

	async def check(self, bot: Bot, user_id: int) -> bool | None:
		key = self._key(bot.id, user_id)
		try:
			cached = await self.repository.get(key)
		except RedisError:
			logger.warning("Could not read the channel membership cache")
			cached = None

		age = time() - cached.checked_at if cached is not None else MEMBERSHIP_TTL
		if cached is not None and age < FRESH_FOR:
			return cached.subscribed

		task = self._checks.get(key)
		if task is None or task.done():
			task = asyncio.create_task(self._refresh(bot, user_id, key, cached))
			self._checks[key] = task
			task.add_done_callback(lambda task: self._finish_check(key, task))

		if cached is not None and age < MEMBERSHIP_TTL:
			return cached.subscribed
		return await asyncio.shield(task)

	async def apply_update(self, bot_id: int, update_id: int, event: ChatMemberUpdated) -> None:
		if event.chat.id != self.channel_id:
			return
		member = event.new_chat_member
		status = CachedMembership(is_subscribed(member), int(event.date.timestamp()), update_id)
		try:
			await self.repository.save(self._key(bot_id, member.user.id), status)
		except RedisError:
			logger.warning("Could not cache the channel membership update")

	async def _refresh(self, bot: Bot, user_id: int, key: str, previous: CachedMembership | None) -> bool | None:
		checked_at = int(time())
		try:
			member = await bot.get_chat_member(chat_id=self.channel_id, user_id=user_id)
		except TelegramAPIError:
			logger.warning("Could not verify channel membership")
			return None
		status = CachedMembership(is_subscribed(member), checked_at)
		try:
			return (await self.repository.save(key, status, previous)).subscribed
		except RedisError:
			logger.warning("Could not write the channel membership cache")
			return status.subscribed

	def _finish_check(self, key: str, task: asyncio.Task[bool | None]) -> None:
		if self._checks.get(key) is task:
			self._checks.pop(key)
		if not task.cancelled() and (error := task.exception()) is not None:
			logger.error("Channel membership check failed", exc_info=error)

	async def close(self) -> None:
		checks = list(self._checks.values())
		for task in checks:
			task.cancel()
		await asyncio.gather(*checks, return_exceptions=True)
