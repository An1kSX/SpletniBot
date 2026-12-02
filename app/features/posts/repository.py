from asyncpg import Connection, Pool
from redis.asyncio import Redis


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
