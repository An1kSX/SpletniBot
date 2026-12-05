import asyncio
import json
from datetime import UTC, datetime
from time import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import GetChatMember
from aiogram.types import Chat, ChatMemberLeft, ChatMemberMember, ChatMemberUpdated, User
from fakeredis.aioredis import FakeRedis

from app.features.accounts import ChannelMembership
from app.features.accounts.repository import MEMBERSHIP_TTL
from app.features.accounts.schemas import CachedMembership

CHANNEL_ID = -100123
USER = User(id=42, is_bot=False, first_name="User")
BOT_ID = 123456
KEY = f"spletni:{BOT_ID}:membership:{CHANNEL_ID}:{USER.id}"


def test_fresh_membership_uses_redis_and_stale_checks_are_shared():
	async def scenario():
		started = asyncio.Event()
		finish = asyncio.Event()

		async def check_member(**kwargs):
			started.set()
			await finish.wait()
			return ChatMemberLeft(user=USER)

		bot = SimpleNamespace(id=BOT_ID, get_chat_member=AsyncMock(side_effect=check_member))
		async with FakeRedis() as redis:
			membership = ChannelMembership(redis, CHANNEL_ID)
			await membership.repository.save(KEY, CachedMembership(True, int(time()) - 60))
			assert await membership.check(bot, USER.id) is True
			bot.get_chat_member.assert_not_awaited()

			await redis.delete(KEY)
			await membership.repository.save(KEY, CachedMembership(True, int(time()) - 300))
			assert await membership.check(bot, USER.id) is True
			await asyncio.wait_for(started.wait(), timeout=1)
			assert await membership.check(bot, USER.id) is True
			pending = membership._checks[KEY]
			assert not pending.done()
			finish.set()
			assert await asyncio.wait_for(pending, timeout=1) is False
			assert await membership.check(bot, USER.id) is False
			bot.get_chat_member.assert_awaited_once_with(chat_id=CHANNEL_ID, user_id=USER.id)

	asyncio.run(scenario())


def test_expired_membership_waits_and_telegram_error_does_not_extend_cache():
	async def scenario():
		bot = SimpleNamespace(id=BOT_ID, get_chat_member=AsyncMock())
		async with FakeRedis() as redis:
			membership = ChannelMembership(redis, CHANNEL_ID)
			old = json.dumps({"subscribed": True, "checked_at": int(time()) - MEMBERSHIP_TTL, "update_id": 0})
			await redis.set(KEY, old, ex=60)
			bot.get_chat_member.side_effect = TelegramNetworkError(
				GetChatMember(chat_id=CHANNEL_ID, user_id=USER.id), "test error"
			)
			assert await membership.check(bot, USER.id) is None
			assert await redis.get(KEY) == old.encode()
			assert await redis.ttl(KEY) <= 60

			await redis.delete(KEY)
			bot.get_chat_member.side_effect = None
			bot.get_chat_member.return_value = ChatMemberMember(user=USER)
			assert await membership.check(bot, USER.id) is True
			assert await redis.ttl(KEY) > MEMBERSHIP_TTL - 5
			assert bot.get_chat_member.await_count == 2

	asyncio.run(scenario())


def test_membership_event_wins_over_in_flight_check_and_older_event():
	async def scenario():
		started = asyncio.Event()
		finish = asyncio.Event()

		async def check_member(**kwargs):
			started.set()
			await finish.wait()
			return ChatMemberMember(user=USER)

		bot = SimpleNamespace(id=BOT_ID, get_chat_member=AsyncMock(side_effect=check_member))
		async with FakeRedis() as redis:
			membership = ChannelMembership(redis, CHANNEL_ID)
			cold_check = asyncio.create_task(membership.check(bot, USER.id))
			await asyncio.wait_for(started.wait(), timeout=1)
			assert not cold_check.done()
			left = ChatMemberUpdated(
				chat=Chat(id=CHANNEL_ID, type="channel"),
				from_user=USER,
				date=datetime.now(UTC),
				old_chat_member=ChatMemberMember(user=USER),
				new_chat_member=ChatMemberLeft(user=USER),
			)
			await membership.apply_update(BOT_ID, 2, left)
			await membership.apply_update(BOT_ID, 1, left.model_copy(update={"new_chat_member": left.old_chat_member}))
			finish.set()
			assert await asyncio.wait_for(cold_check, timeout=1) is False
			assert await membership.check(bot, USER.id) is False
			bot.get_chat_member.assert_awaited_once()

	asyncio.run(scenario())
