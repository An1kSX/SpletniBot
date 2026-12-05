from asyncpg import Connection, Pool

from app.features.accounts import Role


class AdminRepository:
	def __init__(self, pool: Pool):
		self.pool = pool

	async def set_working(self, working: bool) -> None:
		await self.pool.execute("UPDATE bot_settings SET value = $1 WHERE setting_key = 'is_working'", str(working))

	async def banned_ids(self) -> list[int]:
		rows = await self.pool.fetch("SELECT user_id FROM banned ORDER BY user_id")
		return [row["user_id"] for row in rows]

	async def ban(self, user_id: int, connection: Connection | None = None, *, allow_existing: bool = False) -> bool:
		database = connection or self.pool
		return await database.fetchval(
			"""
			WITH target AS (
				SELECT telegram_id FROM users WHERE telegram_id = $1 AND role_id = 3 FOR UPDATE
			), added AS (
				INSERT INTO banned (user_id, banned_at)
				SELECT telegram_id, now() FROM target
				ON CONFLICT (user_id) DO NOTHING
				RETURNING user_id
			)
			SELECT EXISTS (SELECT 1 FROM added) OR ($2 AND EXISTS (SELECT 1 FROM target))
			""",
			user_id,
			allow_existing,
		)

	async def unban(self, user_id: int) -> bool:
		return bool(await self.pool.fetchval("DELETE FROM banned WHERE user_id = $1 RETURNING user_id", user_id))

	async def change_role(self, user_id: int, role: Role) -> bool:
		previous = Role.USER if role == Role.ADMIN else Role.ADMIN

		async with self.pool.acquire() as connection, connection.transaction():
			if role == Role.ADMIN:
				await connection.execute(
					"INSERT INTO users (telegram_id, first_name) VALUES ($1, '') ON CONFLICT (telegram_id) DO NOTHING",
					user_id,
				)

			await connection.fetchval("SELECT telegram_id FROM users WHERE telegram_id = $1 FOR UPDATE", user_id)
			updated = await connection.fetchval(
				"""
				UPDATE users SET role_id = $2
				WHERE telegram_id = $1 AND role_id = $3
				AND NOT EXISTS (SELECT 1 FROM banned WHERE user_id = $1)
				RETURNING telegram_id
				""",
				user_id,
				role.value,
				previous.value,
			)

		return updated is not None

	async def recipients(self) -> list[int]:
		rows = await self.pool.fetch(
			"""
			SELECT telegram_id FROM users
			WHERE role_id = 3 AND NOT EXISTS (SELECT 1 FROM banned WHERE user_id = telegram_id)
			ORDER BY telegram_id
			"""
		)
		return [row["telegram_id"] for row in rows]
