from aiogram.types import User
from asyncpg import Connection, Pool, Record

from .schemas import Account, Role

ACCOUNT_FIELDS = """
	u.telegram_id, u.nickname, u.username, u.first_name, u.last_name, u.role_id, u.accepted_rules,
	EXISTS (SELECT 1 FROM banned AS b WHERE b.user_id = u.telegram_id) AS is_banned
"""


def account_from_record(row: Record) -> Account:
	return Account(
		id=row["telegram_id"],
		nickname=row["nickname"],
		username=row["username"],
		first_name=row["first_name"],
		last_name=row["last_name"],
		role=Role(row["role_id"]),
		accepted_rules=row["accepted_rules"],
		is_banned=row["is_banned"],
	)


class AccountRepository:
	def __init__(self, pool: Pool):
		self.pool = pool

	async def get(self, user_id: int, connection: Connection | None = None) -> Account | None:
		database = connection or self.pool
		row = await database.fetchrow(f"SELECT {ACCOUNT_FIELDS} FROM users AS u WHERE u.telegram_id = $1", user_id)
		return account_from_record(row) if row else None

	async def save_profile(self, user: User, role: Role) -> Account:
		row = await self.pool.fetchrow(
			f"""
			INSERT INTO users AS u (telegram_id, username, first_name, last_name, role_id)
			VALUES ($1, $2, $3, $4, $5)
			ON CONFLICT (telegram_id) DO UPDATE SET
				username = EXCLUDED.username,
				first_name = EXCLUDED.first_name,
				last_name = EXCLUDED.last_name,
				role_id = LEAST(u.role_id, EXCLUDED.role_id)
			RETURNING {ACCOUNT_FIELDS}
			""",
			user.id,
			user.username,
			user.first_name,
			user.last_name,
			role.value,
		)
		return account_from_record(row)

	async def working(self) -> bool:
		return await self.pool.fetchval("SELECT value::boolean FROM bot_settings WHERE setting_key = 'is_working'")

	async def accept_rules(self, user_id: int) -> None:
		await self.pool.execute("UPDATE users SET accepted_rules = TRUE WHERE telegram_id = $1", user_id)

	async def set_nickname(self, user_id: int, nickname: str | None, *, user_only: bool = False) -> str:
		async with self.pool.acquire() as connection, connection.transaction():
			if nickname is not None:
				await connection.execute("SELECT pg_advisory_xact_lock(529737, hashtext(lower($1)))", nickname)
				taken = await connection.fetchval(
					"SELECT EXISTS (SELECT 1 FROM users WHERE lower(nickname) = lower($1) AND telegram_id <> $2)",
					nickname,
					user_id,
				)
				if taken:
					return "Этот никнейм занят"

			updated = await connection.fetchval(
				"""
				UPDATE users SET nickname = $2
				WHERE telegram_id = $1 AND (NOT $3 OR role_id = 3)
				RETURNING telegram_id
				""",
				user_id,
				nickname,
				user_only,
			)
			if updated is None:
				return "Пользователь не найден"
		return ""
