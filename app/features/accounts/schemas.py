from dataclasses import dataclass
from enum import IntEnum


class Role(IntEnum):
	SUPERADMIN = 1
	ADMIN = 2
	USER = 3

	@property
	def is_admin(self) -> bool:
		return self != Role.USER


@dataclass(frozen=True, slots=True)
class Account:
	id: int
	nickname: str | None
	username: str | None
	first_name: str
	last_name: str | None
	role: Role
	accepted_rules: bool
	is_banned: bool


@dataclass(frozen=True, slots=True)
class CachedMembership:
	subscribed: bool
	checked_at: int
	update_id: int = 0
