import csv
from pathlib import Path

from app.features.accounts import Role

from .schemas import LegacyAccount, LegacySnapshot


def read_rows(path: Path, required: set[str]) -> list[dict[str, str]]:
	with path.open(encoding="utf-8-sig", newline="") as stream:
		reader = csv.DictReader(stream)
		missing = required.difference(reader.fieldnames or [])
		if missing:
			raise ValueError(f"{path.name}: отсутствуют столбцы {', '.join(sorted(missing))}.")

		rows = list(reader)
		if any(None in row or any(value is None for value in row.values()) for row in rows):
			raise ValueError(f"{path.name}: одна или несколько строк содержат неверное число полей.")
		return rows


def read_number(value: str | int, label: str) -> int:
	try:
		number = int(value)
	except (ValueError, TypeError):
		raise ValueError(f"{label}: ожидалось целое число.") from None
	if not 0 < number < 2**63 - 1:
		raise ValueError(f"{label}: число вне допустимого диапазона.")
	return number


def read_flag(value: str, label: str) -> bool:
	flag = value.strip().lower()
	if flag in {"1", "true", "t"}:
		return True
	if flag in {"0", "false", "f"}:
		return False
	raise ValueError(f"{label}: ожидалось логическое значение.")


def read_nickname(value: str) -> str | None:
	nickname = value.strip()
	return nickname if nickname and nickname.lower() not in {"splt_user", "splt_admin"} else None


def load_snapshot(directory: Path, next_number: int | None) -> LegacySnapshot:
	users = read_rows(directory / "users.csv", {"id", "nickname", "username", "first_name", "is_banned"})
	admins = read_rows(directory / "admins.csv", {"id", "nickname", "superadmin"})
	settings = read_rows(directory / "bot_settings.csv", {"is_working"})

	if len(settings) != 1:
		raise ValueError("bot_settings.csv: ожидается одна строка настроек.")
	if next_number is None:
		next_number = settings[0].get("anon_num")
	if not next_number:
		raise ValueError("В выгрузке отсутствует anon_num. Передайте следующий номер через --next-post-number.")

	accounts = {}
	for row_number, row in enumerate(users, start=2):
		label = f"users.csv, строка {row_number}"
		user_id = read_number(row["id"], label)
		if user_id in accounts:
			raise ValueError(f"{label}: дублируется ID пользователя.")
		accounts[user_id] = LegacyAccount(
			user_id,
			read_nickname(row["nickname"]),
			row["username"] or None,
			row["first_name"],
			Role.USER,
			read_flag(row["is_banned"], label),
		)

	for row_number, row in enumerate(admins, start=2):
		label = f"admins.csv, строка {row_number}"
		user_id = read_number(row["id"], label)
		user = accounts.get(user_id)
		if user and user.role.is_admin:
			raise ValueError(f"{label}: дублируется ID администратора.")
		accounts[user_id] = LegacyAccount(
			user_id,
			read_nickname(row["nickname"]),
			user.username if user else None,
			user.first_name if user else "",
			Role.SUPERADMIN if read_flag(row["superadmin"], label) else Role.ADMIN,
			user.banned if user else False,
		)

	return LegacySnapshot(
		list(accounts.values()),
		read_number(next_number, "Следующий номер публикации"),
		read_flag(settings[0]["is_working"], "bot_settings.csv"),
	)
