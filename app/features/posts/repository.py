from asyncpg import Connection, Pool
from redis.asyncio import Redis

from .schemas import PublishedPost


class PostRepository:
	def __init__(self, pool: Pool):
		self.pool = pool

	async def next_number(self, connection: Connection | None = None) -> int:
		database = connection or self.pool
		return await database.fetchval(
			"""
			UPDATE bot_settings SET value = (value::bigint + 1)::text
			WHERE setting_key = 'post_num'
			RETURNING value::bigint - 1
			"""
		)

	async def set_number(self, number: int) -> None:
		await self.pool.execute("UPDATE bot_settings SET value = $1 WHERE setting_key = 'post_num'", str(number))

	async def link_publication(
		self,
		moderation_chat_id: int,
		moderation_message_id: int,
		author_id: int,
		channel_id: int,
		channel_message_ids: list[int],
		connection: Connection | None = None,
	) -> None:
		database = connection or self.pool
		await database.execute(
			"""
			INSERT INTO published_posts
				(moderation_chat_id, moderation_message_id, author_id, channel_id, channel_message_ids)
			VALUES ($1, $2, $3, $4, $5)
			""",
			moderation_chat_id,
			moderation_message_id,
			author_id,
			channel_id,
			channel_message_ids,
		)

	async def lock_publication(self, connection: Connection, chat_id: int, message_id: int) -> PublishedPost | None:
		row = await connection.fetchrow(
			"""
			SELECT author_id, channel_id, channel_message_ids, is_deleted
			FROM published_posts
			WHERE moderation_chat_id = $1 AND moderation_message_id = $2
			FOR UPDATE
			""",
			chat_id,
			message_id,
		)
		return PublishedPost(**row) if row else None

	async def mark_deleted(self, connection: Connection, chat_id: int, message_id: int) -> None:
		await connection.execute(
			"""
			UPDATE published_posts SET is_deleted = TRUE
			WHERE moderation_chat_id = $1 AND moderation_message_id = $2
			""",
			chat_id,
			message_id,
		)


class PostLimits:
	def __init__(self, redis: Redis, bot_id: int):
		self.redis = redis
		self.bot_id = bot_id

	def key(self, name: str, user_id: int) -> str:
		return f"spletni:{self.bot_id}:limit:{name}:{user_id}"

	async def allows(self, name: str, user_id: int, limit: int, seconds: int) -> bool:
		key = self.key(name, user_id)
		async with self.redis.pipeline(transaction=True) as pipeline:
			pipeline.incr(key)
			pipeline.expire(key, seconds, nx=True)
			count, _ = await pipeline.execute()
		return count <= limit

	async def refund(self, name: str, user_id: int) -> None:
		await self.redis.eval(
			"""
			local count = tonumber(redis.call('GET', KEYS[1]) or '0')
			if count > 0 then
				redis.call('DECR', KEYS[1])
			end
			""",
			1,
			self.key(name, user_id),
		)
