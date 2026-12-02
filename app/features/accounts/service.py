from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import User

from app.core import Settings

from .repository import AccountRepository
from .schemas import Account, Role


class AccountService:
	def __init__(self, repository: AccountRepository, settings: Settings):
		self.repository = repository
		self.settings = settings

	async def access(self, user: User, bot: Bot) -> tuple[Account | None, str]:
		account = await self.repository.get(user.id)
		if account and account.is_banned:
			return None, "Доступ к боту ограничен"

		role = Role.SUPERADMIN if user.id in self.settings.superadmin_ids else Role.USER
		is_admin = role.is_admin or (account is not None and account.role.is_admin)
		if not is_admin and not await self.repository.working():
			return None, "Бот временно выключен"

		try:
			member = await bot.get_chat_member(chat_id=self.settings.spletni_channel_id, user_id=user.id)
		except TelegramAPIError:
			return None, "Не удалось проверить подписку. Попробуйте позже"

		if member.status in {ChatMemberStatus.LEFT, ChatMemberStatus.KICKED} or (
			member.status == ChatMemberStatus.RESTRICTED and not member.is_member
		):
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
