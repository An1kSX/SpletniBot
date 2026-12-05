from aiogram import Bot
from aiogram.types import User

from app.core import Settings

from .membership import ChannelMembership
from .repository import AccountRepository
from .schemas import Account, Role


class AccountService:
	def __init__(self, repository: AccountRepository, settings: Settings, membership: ChannelMembership):
		self.repository = repository
		self.settings = settings
		self.membership = membership

	async def access(self, user: User, bot: Bot) -> tuple[Account | None, str]:
		account, working = await self.repository.access_state(user.id)
		if account and account.is_banned:
			return None, "Доступ к боту ограничен"

		role = Role.SUPERADMIN if user.id in self.settings.superadmin_ids else Role.USER
		is_admin = role.is_admin or (account is not None and account.role.is_admin)
		if not is_admin and not working:
			return None, "Бот временно выключен"

		subscribed = await self.membership.check(bot, user.id)
		if subscribed is None:
			return None, "Не удалось проверить подписку. Попробуйте позже"

		if not subscribed:
			url = self.settings.spletni_channel_url
			instruction = "Подпишитесь на канал Сплетен и снова нажмите /start"
			return None, f"{instruction}\n{url}" if url else instruction

		if (
			not account
			or account.role > role
			or (account.username, account.first_name, account.last_name)
			!= (
				user.username,
				user.first_name,
				user.last_name,
			)
		):
			account = await self.repository.save_profile(user, role)

		return account, ""

	async def can_moderate(self, user_id: int) -> bool:
		account = await self.repository.get(user_id)
		if account and account.is_banned:
			return False

		return user_id in self.settings.superadmin_ids or (account is not None and account.role.is_admin)

	async def change_nickname(self, user_id: int, value: str, *, user_only: bool = False) -> str:
		nickname = value.strip()
		if len(nickname) > 16:
			return "В никнейме должно быть не больше 16 символов"
		if any(not char.isalnum() and char not in " _-" for char in nickname):
			return "В никнейме можно использовать буквы, цифры, пробел, дефис и подчёркивание"
		if sum(char.isalpha() for char in nickname) < 3:
			return "В никнейме должно быть не меньше трёх букв"
		if nickname.lower() in {"splt_user", "splt_admin"}:
			return "Этот никнейм зарезервирован"

		return await self.repository.set_nickname(user_id, nickname, user_only=user_only)
