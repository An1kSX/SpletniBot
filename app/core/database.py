from pathlib import Path

from asyncpg import Pool, create_pool

from .config import DatabaseSettings

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def database_pool(settings: DatabaseSettings) -> Pool:
	return create_pool(
		host=settings.postgres_host,
		port=settings.postgres_port,
		user=settings.postgres_user,
		password=settings.postgres_password.get_secret_value() or None,
		database=settings.postgres_db,
		min_size=1,
		max_size=10,
		command_timeout=20,
	)


async def initialize_database(pool: Pool) -> None:
	async with pool.acquire() as connection, connection.transaction():
		await connection.execute("SELECT pg_advisory_xact_lock(428075945)")
		await connection.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
