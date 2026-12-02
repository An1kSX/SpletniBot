from dataclasses import dataclass

from app.features.accounts import Role


@dataclass(frozen=True, slots=True)
class LegacyAccount:
	id: int
	nickname: str | None
	username: str | None
	first_name: str
	role: Role
	banned: bool


@dataclass(frozen=True, slots=True)
class LegacySnapshot:
	accounts: list[LegacyAccount]
	next_post_number: int
	is_working: bool
