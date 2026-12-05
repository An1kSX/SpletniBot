import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.methods import CopyMessage, SendMessage
from aiogram.types import Message, MessageEntity, ReplyParameters
from asyncpg import Connection, PostgresError

from app.core import Settings
from app.features.accounts import Account, Role

from .formatting import extract_reply, format_media_caption, format_post, utf16_length, with_sender_id
from .keyboard import publication_keyboard
from .repository import PostLimits, PostRepository
from .schemas import AlbumMedia, PostCategory

logger = logging.getLogger(__name__)


class PostService:
	def __init__(self, settings: Settings, repository: PostRepository, limits: PostLimits):
		self.settings = settings
		self.repository = repository
		self.limits = limits

	async def signature(self, account: Account, *, as_admin: bool = False, connection: Connection | None = None) -> str:
		if as_admin:
			return "№креатор" if account.role == Role.SUPERADMIN else "№admin"
		if account.nickname:
			return f"(c) {account.nickname}"
		return f"№{await self.repository.next_number(connection)}"

	async def allow_post(self, account: Account) -> bool:
		return account.role.is_admin or await self.limits.allows(
			"posts", account.id, self.settings.flood_limit, self.settings.flood_window_seconds
		)

	async def publish_text(
		self,
		bot: Bot,
		message: Message,
		account: Account,
		category: PostCategory,
		text: str,
		entities: list[MessageEntity] | None,
		*,
		as_admin: bool = False,
	) -> str:
		body, entities, reply_id = extract_reply(text, entities, self.settings.reply_url)

		if not body.strip():
			return "Добавьте текст сообщения"
		if utf16_length(body) > 4000:
			return "Сообщение должно содержать не больше 4000 символов"
		if not await self.allow_post(account):
			return "Слишком много сообщений подряд. Подождите несколько секунд"

		signature = await self.signature(account, as_admin=as_admin)
		output, formatted = format_post(body, entities, category, signature)

		try:
			published = await bot.send_message(
				self.settings.spletni_channel_id,
				output,
				entities=formatted,
				reply_parameters=ReplyParameters(message_id=reply_id, allow_sending_without_reply=True)
				if reply_id
				else None,
			)
			preview, preview_entities = with_sender_id(body, entities, account.id)
			await self.link_copy(
				bot,
				account.id,
				published.message_id,
				SendMessage(chat_id=self.settings.admin_group_id, text=preview, entities=preview_entities),
			)
		except (TelegramAPIError, PostgresError):
			logger.exception("Could not publish text from Telegram user %s", account.id)
			return "Не удалось опубликовать сообщение. Попробуйте позже"

		await self.archive(bot, message)
		return ""

	async def publish_audio(
		self,
		bot: Bot,
		message: Message,
		account: Account,
		caption: str,
		entities: list[MessageEntity],
		category: PostCategory,
		reply_id: int | None,
	) -> None:
		message_id = await self.publish_media(
			bot, account, message.chat.id, message.message_id, caption, entities, category, reply_id
		)
		preview, preview_entities = with_sender_id(caption, entities, account.id, separator="\n\n")
		await self.link_copy(
			bot,
			account.id,
			message_id,
			CopyMessage(
				chat_id=self.settings.admin_group_id,
				from_chat_id=message.chat.id,
				message_id=message.message_id,
				caption=preview,
				caption_entities=preview_entities,
			),
		)

	async def link_copy(self, bot: Bot, author_id: int, message_id: int, copy: SendMessage | CopyMessage) -> None:
		settings = self.settings
		copy.reply_markup = publication_keyboard(f"{settings.reply_url}{message_id}", settings.telegram_premium_emoji)
		preview = None

		try:
			preview = await bot(copy)
			await self.repository.link_publication(
				settings.admin_group_id, preview.message_id, author_id, settings.spletni_channel_id, [message_id]
			)
		except Exception:
			await self.discard_messages(bot, settings.spletni_channel_id, [message_id])
			if preview is not None:
				await self.discard_messages(bot, settings.admin_group_id, [preview.message_id])
			raise

	async def publish_media(
		self,
		bot: Bot,
		account: Account,
		source_chat_id: int,
		source_message_id: int,
		caption: str,
		entities: list[MessageEntity] | None,
		category: PostCategory,
		reply_id: int | None,
		connection: Connection | None = None,
	) -> int:
		signature = await self.signature(account, connection=connection)
		output, formatted = format_media_caption(caption, entities, category, signature)

		published = await bot.copy_message(
			self.settings.spletni_channel_id,
			source_chat_id,
			source_message_id,
			caption=output,
			caption_entities=formatted,
			reply_parameters=ReplyParameters(message_id=reply_id, allow_sending_without_reply=True)
			if reply_id
			else None,
		)
		return published.message_id

	async def publish_album(
		self,
		bot: Bot,
		account: Account,
		media: list[AlbumMedia],
		caption: str,
		entities: list[MessageEntity],
		category: PostCategory,
		reply_id: int | None,
		connection: Connection,
	) -> list[int]:
		signature = await self.signature(account, connection=connection)
		output, formatted = format_media_caption(caption, entities, category, signature)

		items = media.copy()
		caption_index = next((index for index, item in enumerate(items) if item.caption), 0)
		items[caption_index] = items[caption_index].model_copy(
			update={"caption": output, "caption_entities": formatted}
		)

		published = await bot.send_media_group(
			self.settings.spletni_channel_id,
			items,
			reply_parameters=ReplyParameters(message_id=reply_id, allow_sending_without_reply=True)
			if reply_id
			else None,
		)
		return [message.message_id for message in published]

	async def discard_messages(self, bot: Bot, chat_id: int, message_ids: list[int]) -> None:
		try:
			await bot.delete_messages(chat_id, message_ids)
		except TelegramAPIError:
			logger.exception(
				"Could not remove incomplete publication messages %s in Telegram chat %s", message_ids, chat_id
			)

	async def archive(self, bot: Bot, message: Message, *, album_ids: list[int] | None = None) -> None:
		try:
			if album_ids:
				await bot.forward_messages(self.settings.secret_channel_id, message.chat.id, album_ids)
			else:
				await bot.forward_message(self.settings.secret_channel_id, message.chat.id, message.message_id)
		except TelegramAPIError:
			logger.exception("Could not archive Telegram message %s", message.message_id)
