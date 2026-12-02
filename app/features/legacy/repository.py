from asyncpg import Pool

from .schemas import LegacySnapshot


async def import_snapshot(pool: Pool, snapshot: LegacySnapshot) -> bool:
	async with pool.acquire() as connection, connection.transaction():
		stamp = await connection.fetchval(
			"""
			INSERT INTO bot_settings (setting_key, value) VALUES ('legacy_csv_imported', 'True')
			ON CONFLICT (setting_key) DO NOTHING RETURNING value
			"""
		)
		if stamp is None:
			return False

		await connection.executemany(
			"""
			INSERT INTO users (telegram_id, nickname, username, first_name, role_id, accepted_rules)
			VALUES ($1, $2, $3, $4, $5, TRUE)
			ON CONFLICT (telegram_id) DO UPDATE SET
				nickname = COALESCE(users.nickname, EXCLUDED.nickname),
				role_id = LEAST(users.role_id, EXCLUDED.role_id),
				accepted_rules = TRUE
			""",
			[(user.id, user.nickname, user.username, user.first_name, user.role.value) for user in snapshot.accounts],
		)
		await connection.executemany(
			"INSERT INTO banned (user_id) VALUES ($1) ON CONFLICT (user_id) DO NOTHING",
			[(user.id,) for user in snapshot.accounts if user.banned],
		)
		await connection.execute(
			"UPDATE bot_settings SET value = GREATEST(value::bigint, $1::bigint)::text WHERE setting_key = 'post_num'",
			snapshot.next_post_number,
		)
		await connection.execute(
			"UPDATE bot_settings SET value = $1 WHERE setting_key = 'is_working'", str(snapshot.is_working)
		)

	return True
