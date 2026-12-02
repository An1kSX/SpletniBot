import argparse
import asyncio
from pathlib import Path

from app.core import DatabaseSettings, database_pool, initialize_database

from .repository import import_snapshot
from .schemas import LegacySnapshot
from .service import load_snapshot


async def migrate(snapshot: LegacySnapshot) -> bool:
	async with database_pool(DatabaseSettings()) as pool:
		await initialize_database(pool)
		return await import_snapshot(pool, snapshot)


def main() -> None:
	parser = argparse.ArgumentParser(description="Перенос данных из CSV-выгрузки старого бота.")
	parser.add_argument("directory", type=Path, help="Каталог с users.csv, admins.csv и bot_settings.csv")
	parser.add_argument("--next-post-number", type=int, help="Следующий анонимный номер, если в CSV нет anon_num")
	parser.add_argument("--dry-run", action="store_true", help="Проверить файлы без подключения к PostgreSQL")
	args = parser.parse_args()

	try:
		snapshot = load_snapshot(args.directory, args.next_post_number)
	except (OSError, ValueError) as error:
		parser.error(str(error))

	admins = sum(user.role.is_admin for user in snapshot.accounts)
	banned = sum(user.banned for user in snapshot.accounts)
	print(f"Пользователей: {len(snapshot.accounts) - admins}. Администраторов: {admins}. Банов: {banned}.")
	print(f"Следующий номер публикации: {snapshot.next_post_number}.")

	if not args.dry_run:
		print("Импорт завершён." if asyncio.run(migrate(snapshot)) else "В эту базу данные уже импортировались.")


if __name__ == "__main__":
	main()
