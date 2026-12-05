import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import InputMediaPhoto, InputMediaVideo, Message, MessageEntity, ReplyParameters
from asyncpg import Connection, Record
from pydantic import TypeAdapter

from app.features.accounts import Account, AccountRepository
from app.features.admin import AdminRepository
from app.features.posts import (
	AlbumMedia,
	PostCategory,
	PostService,
	extract_reply,
	publication_keyboard,
	utf16_length,
	with_sender_id,
)

from .keyboard import moderation_keyboard
from .repository import ModerationRepository
from .schemas import MediaDecision

ENTITIES = TypeAdapter(list[MessageEntity])
ALBUM_MEDIA = TypeAdapter(list[AlbumMedia])
logger = logging.getLogger(__name__)


def album_item(message: Message) -> AlbumMedia:
	if message.video:
		return InputMediaVideo(
			type="video",
			media=message.video.file_id,
			caption=message.caption,
			caption_entities=message.caption_entities,
			show_caption_above_media=message.show_caption_above_media,
			has_spoiler=message.has_media_spoiler,
		)

	return InputMediaPhoto(
		type="photo",
		media=message.photo[-1].file_id,
		caption=message.caption,
		caption_entities=message.caption_entities,
		show_caption_above_media=message.show_caption_above_media,
		has_spoiler=message.has_media_spoiler,
	)


class ModerationService:
	def __init__(self, repository: ModerationRepository, accounts: AccountRepository, posts: PostService):
		self.repository = repository
		self.accounts = accounts
		self.posts = posts

	async def submit(
		self,
		bot: Bot,
		message: Message,
		account: Account,
		category: PostCategory,
		media_album: list[Message] | None = None,
	) -> str | None:
		settings = self.posts.settings
		album = media_album if media_album and len(media_album) > 1 else []
		primary = next((item for item in album if item.caption), message)
		caption, entities, reply_id = extract_reply(primary.caption or "", primary.caption_entities, settings.reply_url)

		if utf16_length(caption) > 960:
			return "Сократите подпись к медиа до 960 символов"
		if not await self.posts.allow_post(account):
			return "Слишком много сообщений подряд. Подождите несколько секунд"

		items = [album_item(item) for item in album]
		preview_ids = []

		try:
			async with self.repository.pool.acquire() as connection, connection.transaction():
				submission_id = await self.repository.add(
					connection,
					account.id,
					message.message_id,
					caption,
					ENTITIES.dump_json(entities, exclude_none=True).decode(),
					reply_id,
					category.value,
					media_group_id=message.media_group_id,
					album_json=ALBUM_MEDIA.dump_json(items, exclude_unset=True).decode(),
				)
				if submission_id is None:
					return None

				keyboard = moderation_keyboard(submission_id, settings.telegram_premium_emoji)
				if items:
					previews = await bot.send_media_group(settings.admin_group_id, items)
					preview_ids.extend(preview.message_id for preview in previews)
					text, text_entities = with_sender_id("", None, account.id)
					control = await bot.send_message(
						settings.admin_group_id,
						text,
						entities=text_entities,
						reply_parameters=ReplyParameters(message_id=preview_ids[0]),
						reply_markup=keyboard,
					)
				else:
					text, text_entities = with_sender_id(caption, entities, account.id, separator="\n\n")
					control = await bot.copy_message(
						settings.admin_group_id,
						message.chat.id,
						message.message_id,
						caption=text,
						caption_entities=text_entities,
						reply_markup=keyboard,
					)

				preview_ids.append(control.message_id)
				await self.repository.link_preview(connection, submission_id, control.message_id, preview_ids[:-1])
		except Exception:
			if preview_ids:
				try:
					await bot.delete_messages(settings.admin_group_id, preview_ids)
				except TelegramAPIError:
					logger.exception(
						"Could not remove incomplete moderation preview for Telegram message %s", message.message_id
					)
			raise

		await self.posts.archive(bot, message, album_ids=[item.message_id for item in album] or None)
		return ""

	async def resolve(self, bot: Bot, preview_id: int, decision: MediaDecision) -> tuple[list[int], str]:
		settings = self.posts.settings
		published_ids = []

		try:
			async with self.repository.pool.acquire() as connection, connection.transaction():
				row = await self.repository.lock(connection, decision.submission_id, preview_id)
				if row is None or row["status"] == "rejected":
					return [], "Медиа уже обработано"

				if not decision.approve:
					if row["status"] != "pending":
						return [], "Медиа уже обработано"
					await self.repository.resolve(connection, decision.submission_id, False)
					return [*row["moderation_album_ids"], preview_id], ""

				if row["status"] == "pending":
					account = await self.accounts.get(row["author_id"], connection)
					if account is None or account.is_banned:
						return [], "Публикация недоступна. Отклоните медиа или снимите блокировку"

					published_ids = await self.publish(bot, account, preview_id, row, connection)
					await self.posts.repository.link_publication(
						settings.admin_group_id,
						preview_id,
						account.id,
						settings.spletni_channel_id,
						published_ids,
						connection,
					)
					await self.repository.resolve(connection, decision.submission_id, True)
		except Exception:
			if published_ids:
				await self.posts.discard_messages(bot, settings.spletni_channel_id, published_ids)
			raise

		try:
			if not await self.refresh_keyboard(bot, settings.admin_group_id, preview_id):
				return [], "Медиа уже обработано"
		except TelegramAPIError:
			logger.exception("Could not add publication controls to media preview %s", preview_id)
			return [], "Медиа опубликовано. Нажмите «Опубликовать» ещё раз, чтобы обновить кнопки"

		return [], ""

	async def publish(
		self, bot: Bot, account: Account, preview_id: int, submission: Record, connection: Connection
	) -> list[int]:
		entities = ENTITIES.validate_json(submission["caption_entities"])
		category = PostCategory(submission["category"])
		album = ALBUM_MEDIA.validate_json(submission["media_album"])
		caption = submission["caption"]
		reply_id = submission["reply_message_id"]
		if album:
			return await self.posts.publish_album(
				bot, account, album, caption, entities, category, reply_id, connection
			)

		message_id = await self.posts.publish_media(
			bot,
			account,
			self.posts.settings.admin_group_id,
			preview_id,
			caption,
			entities,
			category,
			reply_id,
			connection,
		)
		return [message_id]

	async def remove_publication(
		self, bot: Bot, chat_id: int, preview_id: int, admin: AdminRepository, *, ban: bool
	) -> str:
		repository = self.posts.repository
		async with repository.pool.acquire() as connection, connection.transaction():
			post = await repository.lock_publication(connection, chat_id, preview_id)
			if post is None:
				return "Связь с публикацией не найдена"

			if ban:
				if post.author_id in self.posts.settings.superadmin_ids or not await admin.ban(
					post.author_id, connection, allow_existing=True
				):
					return "Администратора нельзя заблокировать"

			if not post.is_deleted:
				await bot.delete_messages(post.channel_id, post.channel_message_ids)
				await repository.mark_deleted(connection, chat_id, preview_id)

		return ""

	async def refresh_keyboard(self, bot: Bot, chat_id: int, preview_id: int) -> bool:
		repository = self.posts.repository
		async with repository.pool.acquire() as connection, connection.transaction():
			post = await repository.lock_publication(connection, chat_id, preview_id)
			if post is None:
				return False

			keyboard = publication_keyboard(post.url, self.posts.settings.telegram_premium_emoji)
			try:
				await bot.edit_message_reply_markup(chat_id=chat_id, message_id=preview_id, reply_markup=keyboard)
			except TelegramBadRequest as error:
				if not error.message.startswith("Bad Request: message is not modified"):
					raise

		return True
