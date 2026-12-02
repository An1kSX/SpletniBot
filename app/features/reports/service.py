import logging
import re
from urllib.parse import parse_qs, urlsplit

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, ReplyParameters

from app.core import Settings

from .keyboard import report_keyboard
from .repository import ReportRepository
from .schemas import PostLink, ReportCard, ReportReason

logger = logging.getLogger(__name__)

POST_PATH = re.compile(r"(?:c/([1-9][0-9]*)|(?:s/)?([a-zA-Z][a-zA-Z0-9_]*))/([1-9][0-9]{0,9})")


class ReportService:
	def __init__(self, repository: ReportRepository, settings: Settings):
		self.repository = repository
		self.settings = settings

	async def post_link(self, bot: Bot, text: str) -> PostLink | None:
		value = text.strip()
		if "://" not in value:
			value = f"https://{value}"

		try:
			url = urlsplit(value)
		except ValueError:
			return None

		if url.scheme not in {"http", "https"} or url.netloc.lower() != "t.me":
			return None
		if {"comment", "thread"}.intersection(parse_qs(url.query, keep_blank_values=True)):
			return None

		match = POST_PATH.fullmatch(url.path.strip("/"))
		if match is None:
			return None

		channel_id, username, post_id = match.groups()
		message_id = int(post_id)
		if message_id > 2**31 - 1:
			return None

		if channel_id:
			if f"-100{channel_id}" != str(self.settings.spletni_channel_id):
				return None
			return PostLink(message_id, f"{self.settings.reply_url}{message_id}")

		chat = await bot.get_chat(self.settings.spletni_channel_id)
		usernames = [chat.username, *(chat.active_usernames or [])]
		if username.lower() not in {name.lower() for name in usernames if name}:
			return None

		return PostLink(message_id, f"https://t.me/{username.lower()}/{message_id}")

	async def submit(self, bot: Bot, reporter_id: int, post: PostLink, reason: ReportReason) -> bool:
		settings = self.settings
		message: Message | None = None

		try:
			async with self.repository.pool.acquire() as connection, connection.transaction():
				report_id = await self.repository.add(
					connection, reporter_id, settings.spletni_channel_id, post, reason
				)
				if report_id is None:
					return False

				card = ReportCard(report_id, post.url, reason)
				message = await bot.send_message(
					settings.admin_group_id,
					card.text,
					reply_parameters=ReplyParameters(chat_id=settings.spletni_channel_id, message_id=post.message_id),
					reply_markup=report_keyboard(card, settings.telegram_premium_emoji),
				)
				await self.repository.link_card(connection, report_id, message.chat.id, message.message_id)
		except Exception:
			if message is not None:
				try:
					await bot.delete_message(message.chat.id, message.message_id)
				except TelegramAPIError:
					logger.exception("Could not remove incomplete report card %s", message.message_id)
			raise

		return True
