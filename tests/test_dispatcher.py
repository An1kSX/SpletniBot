import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.methods import CopyMessage, DeleteMessage, DeleteMessages, EditMessageText, GetChatMember, SendMessage
from aiogram.types import (
	Audio,
	CallbackQuery,
	Chat,
	ChatMemberLeft,
	ChatMemberMember,
	ChatMemberUpdated,
	Message,
	MessageId,
	PhotoSize,
	Update,
	User,
)
from fakeredis.aioredis import FakeRedis

from app.core import Settings
from app.features.accounts import Account, AccountRepository, AccountService, ChannelMembership, Role
from app.features.admin import AdminRepository, BroadcastService
from app.features.moderation import ModerationService
from app.features.posts import PostAction, PostCategory, PostLimits, PostRepository, PostService
from app.features.reports import ReportRepository, ReportService
from app.features.reports.schemas import PostLink, ReportCard, ReportDecision, ReportReason, ReportStatus
from app.main import create_dispatcher


class TelegramSession(AiohttpSession):
	def __init__(self, user: User):
		super().__init__()
		self.user = user
		self.messages = []
		self.copies = []
		self.deleted = []
		self.edited = []
		self.membership_checks = 0

	async def make_request(self, bot, method, timeout=None):
		if isinstance(method, GetChatMember):
			self.membership_checks += 1
			return ChatMemberMember(user=self.user)
		if isinstance(method, SendMessage):
			self.messages.append(method)
			return Message(
				message_id=len(self.messages),
				date=datetime.now(UTC),
				chat=Chat(id=method.chat_id, type="private"),
				text=method.text,
			)
		if isinstance(method, CopyMessage):
			self.copies.append(method)
			return MessageId(message_id=100 + len(self.copies))
		if isinstance(method, DeleteMessage):
			self.deleted.append((method.chat_id, method.message_id))
		if isinstance(method, DeleteMessages):
			self.deleted.extend((method.chat_id, message_id) for message_id in method.message_ids)
		if isinstance(method, EditMessageText):
			self.edited.append(method)
		return True


def test_dispatcher_routes_publication_and_admin_workflows():
	async def scenario():
		settings = Settings(
			bot_token="123456:TEST",
			spletni_channel_id=-100123,
			secret_channel_id=-100124,
			admin_group_id=-100125,
			discussion_group_id=-100126,
			telegram_premium_emoji=True,
		)
		user = User(id=42, is_bot=False, first_name="User")
		chat = Chat(id=user.id, type="private")
		account = Account(user.id, None, None, user.first_name, None, Role.USER, False, False)
		accounts = AsyncMock(spec=AccountRepository)
		accounts.get.return_value = account
		accounts.working.return_value = True
		accounts.access_state.side_effect = lambda _: (accounts.get.return_value, accounts.working.return_value)
		post_repo = AsyncMock(spec=PostRepository)
		post_repo.next_number.return_value = 9
		admin = AsyncMock(spec=AdminRepository)
		broadcast = AsyncMock(spec=BroadcastService)
		broadcast.announce.return_value = (2, 0)
		moderation = AsyncMock(spec=ModerationService)
		moderation.submit.return_value = ""
		moderation.remove_publication.return_value = ""
		report_repository = AsyncMock(spec=ReportRepository)
		reports = AsyncMock(spec=ReportService)
		reports.repository = report_repository
		reports.post_link.side_effect = ReportService(report_repository, settings).post_link
		reports.submit.return_value = True
		session = TelegramSession(user)

		def message(number, text):
			return Message(message_id=number, date=datetime.now(UTC), chat=chat, from_user=user, text=text)

		async with FakeRedis() as redis, Bot(token=settings.bot_token.get_secret_value(), session=session) as bot:
			dispatcher = create_dispatcher(RedisStorage(redis))
			dispatcher["accounts"] = AccountService(
				accounts, settings, ChannelMembership(redis, settings.spletni_channel_id)
			)
			dispatcher["posts"] = PostService(settings, post_repo, PostLimits(redis, bot.id))
			dispatcher["settings"] = settings
			dispatcher["broadcast"] = broadcast
			dispatcher["admin"] = admin
			dispatcher["moderation"] = moderation
			dispatcher["reports"] = reports

			await dispatcher.feed_update(bot, Update(update_id=1, message=message(1, "/start")))
			rules = session.messages[-1]
			accept, decline = rules.reply_markup.inline_keyboard[0]
			assert (accept.style, decline.style) == ("success", "danger")
			assert accept.icon_custom_emoji_id and decline.icon_custom_emoji_id
			assert sum(entity.type == "custom_emoji" for entity in rules.entities) == 2

			await dispatcher.feed_update(bot, Update(update_id=2, message=message(2, "Обычный текст")))
			assert not any(item.chat_id == settings.spletni_channel_id for item in session.messages)

			callback = CallbackQuery(
				id="accept",
				from_user=user,
				chat_instance="private",
				message=message(3, "Правила"),
				data=accept.callback_data,
			)
			await dispatcher.feed_update(bot, Update(update_id=3, callback_query=callback))
			accounts.accept_rules.assert_awaited_once_with(user.id)
			accounts.get.return_value = replace(account, accepted_rules=True)

			help_button, recognition = session.messages[-1].reply_markup.keyboard[0]
			assert recognition.style == "primary"
			assert help_button.icon_custom_emoji_id == "5471921818392600919"
			assert recognition.icon_custom_emoji_id == "5470092785094765546"
			await dispatcher.feed_update(bot, Update(update_id=4, message=message(4, recognition.text)))
			cancel = session.messages[-1].reply_markup.keyboard[0][0]
			assert cancel.style == "danger"
			assert cancel.icon_custom_emoji_id == "5465665476971471368"
			await dispatcher.feed_update(bot, Update(update_id=5, message=message(5, "Сообщение")))
			channel_id, channel_post = next(
				(message_id, item)
				for message_id, item in enumerate(session.messages, start=1)
				if item.chat_id == settings.spletni_channel_id
			)
			assert channel_post.text == "Сообщение\n\n#Признание\n💌№9💌"
			assert channel_post.reply_markup is None
			preview_id, admin_copy = next(
				(message_id, item)
				for message_id, item in enumerate(session.messages, start=1)
				if item.chat_id == settings.admin_group_id
			)
			assert admin_copy.text.endswith("ID: 42")
			assert admin_copy.entities[-1].type == "code"
			link, actions = admin_copy.reply_markup.inline_keyboard
			assert link[0].url == f"{settings.reply_url}{channel_id}"
			assert all(button.style is None for button in actions)
			assert [button.icon_custom_emoji_id for button in actions] == ["5472248313216510573", "5472395523220579747"]
			assert [PostAction.unpack(button.callback_data).ban for button in actions] == [False, True]
			post_repo.link_publication.assert_awaited_once_with(
				settings.admin_group_id, preview_id, user.id, settings.spletni_channel_id, [channel_id]
			)
			assert session.messages[-1].text == "Ваше признание опубликовано"

			await dispatcher.feed_update(bot, Update(update_id=6, message=message(6, "/update")))
			broadcast.announce.assert_not_awaited()
			accounts.get.return_value = replace(account, accepted_rules=True, role=Role.SUPERADMIN)
			await dispatcher.feed_update(bot, Update(update_id=7, message=message(7, "/update")))
			broadcast.announce.assert_awaited_once_with(bot)

			discussion = Chat(id=settings.discussion_group_id, type="supergroup")
			for update_id, sender_id, text in [(8, settings.spletni_channel_id, "Публикация"), (9, -100999, "/find")]:
				channel_post = Message(
					message_id=update_id,
					date=datetime.now(UTC),
					chat=discussion,
					sender_chat=Chat(id=sender_id, type="channel"),
					text=text,
				)
				await dispatcher.feed_update(bot, Update(update_id=update_id, message=channel_post))
			assert session.deleted == [(discussion.id, 9)]

			await dispatcher.feed_update(bot, Update(update_id=10, message=message(10, "Признание❤️")))
			assert session.messages[-1].text == "Напишите признание. Оно появится в канале с #Признание"
			await dispatcher.feed_update(bot, Update(update_id=11, message=message(11, "Отменить🚫")))
			assert session.messages[-1].text == "Главное меню"
			admin_button = session.messages[-1].reply_markup.keyboard[-1][0]
			await dispatcher.feed_update(bot, Update(update_id=12, message=message(12, admin_button.text)))
			row = session.messages[-1].reply_markup.keyboard[1]
			assert [button.style for button in row] == ["danger", "success"]
			assert all(button.icon_custom_emoji_id for button in row)
			await dispatcher.feed_update(bot, Update(update_id=13, message=message(13, row[0].text)))
			assert session.messages[-1].text == "Введите ID пользователя"

			await dispatcher.feed_update(bot, Update(update_id=14, message=message(14, "/cancel")))
			await dispatcher.feed_update(bot, Update(update_id=15, message=message(15, recognition.text)))
			photo = PhotoSize(file_id="photo", file_unique_id="unique", width=50, height=50)
			parts = [
				Update(
					update_id=update_id,
					message=Message(
						message_id=message_id,
						date=datetime.now(UTC),
						chat=chat,
						from_user=user,
						media_group_id="album",
						photo=[photo],
					),
				)
				for update_id, message_id in enumerate((102, 101, 103, 102), start=16)
			]
			await asyncio.gather(*(dispatcher.feed_update(bot, update) for update in parts))
			moderation.submit.assert_awaited_once()
			_, lead, _, category, album = moderation.submit.await_args.args
			assert category == PostCategory.RECOGNITION
			assert lead.message_id == 101
			assert [part.message_id for part in album] == [101, 102, 103]
			assert sum(item.text == "Медиа отправлено на проверку" for item in session.messages) == 1

			control = Message(
				message_id=203, date=datetime.now(UTC), chat=Chat(id=settings.admin_group_id, type="supergroup")
			)
			callback = CallbackQuery(
				id="approve", from_user=user, chat_instance="moderation", message=control, data="media:42:1"
			)
			moderation.resolve.return_value = ([201, 202, 203], "")
			await dispatcher.feed_update(bot, Update(update_id=20, callback_query=callback))
			moderation.resolve.assert_awaited_once()
			assert session.deleted[-3:] == [(settings.admin_group_id, message_id) for message_id in (201, 202, 203)]

			moderation.resolve.return_value = ([204], "")
			reject = callback.model_copy(
				update={"id": "reject", "data": "media:43:0", "message": control.model_copy(update={"message_id": 204})}
			)
			await dispatcher.feed_update(bot, Update(update_id=28, callback_query=reject))
			assert session.deleted[-1] == (settings.admin_group_id, 204)

			accounts.get.return_value = replace(account, accepted_rules=True)
			await dispatcher.feed_update(bot, Update(update_id=21, message=message(21, "/report")))
			await dispatcher.feed_update(bot, Update(update_id=22, message=message(22, "https://t.me/c/987/42")))
			assert "Скопируйте ссылку" in session.messages[-1].text

			post = PostLink(42, "https://t.me/c/123/42")
			await dispatcher.feed_update(bot, Update(update_id=23, message=message(23, post.url + "?single")))
			spam = session.messages[-1].reply_markup.inline_keyboard[1][0]
			callback = CallbackQuery(
				id="report",
				from_user=user,
				chat_instance="private",
				message=message(23, "Выберите причину"),
				data=spam.callback_data,
			)
			await dispatcher.feed_update(bot, Update(update_id=24, callback_query=callback))
			reports.submit.assert_awaited_once_with(bot, user.id, post, ReportReason.SPAM)
			assert session.messages[-1].text == "Жалоба отправлена модераторам"

			decision = CallbackQuery(
				id="report-decision",
				from_user=user,
				chat_instance="moderation",
				message=control,
				data=ReportDecision(report_id=16, accept=True).pack(),
			)
			await dispatcher.feed_update(bot, Update(update_id=25, callback_query=decision))
			report_repository.resolve.assert_not_awaited()

			accounts.get.return_value = replace(account, accepted_rules=True, role=Role.SUPERADMIN)
			report_repository.resolve.return_value = ReportCard(16, post.url, ReportReason.SPAM, ReportStatus.ACCEPTED)
			await dispatcher.feed_update(bot, Update(update_id=26, callback_query=decision))
			report_repository.resolve.assert_awaited_once_with(
				16, settings.admin_group_id, control.message_id, user.id, ReportStatus.ACCEPTED
			)
			assert "Подтверждена" in session.edited[-1].text
			assert session.edited[-1].reply_markup.inline_keyboard[0][0].url == post.url
			assert len(session.edited[-1].reply_markup.inline_keyboard) == 1

			action = decision.model_copy(
				update={
					"message": control.model_copy(update={"message_id": preview_id}),
					"data": actions[0].callback_data,
				}
			)
			accounts.get.return_value = replace(account, accepted_rules=True)
			await dispatcher.feed_update(bot, Update(update_id=29, callback_query=action))
			moderation.remove_publication.assert_not_awaited()

			accounts.get.return_value = replace(account, accepted_rules=True, role=Role.ADMIN)
			await dispatcher.feed_update(bot, Update(update_id=30, callback_query=action))
			moderation.remove_publication.assert_awaited_once_with(
				bot, settings.admin_group_id, preview_id, admin, ban=False
			)

			audio = Message(
				message_id=31,
				date=datetime.now(UTC),
				chat=chat,
				from_user=user,
				caption="Подпись",
				audio=Audio(file_id="audio", file_unique_id="unique", duration=2),
			)
			await dispatcher.feed_update(bot, Update(update_id=31, message=audio))
			public_audio, audio_copy = session.copies
			assert public_audio.chat_id == settings.spletni_channel_id
			assert audio_copy.chat_id == settings.admin_group_id
			assert audio_copy.caption == "Подпись\n\nID: 42"
			assert audio_copy.reply_markup.inline_keyboard[0][0].url == f"{settings.reply_url}101"
			post_repo.link_publication.assert_awaited_with(
				settings.admin_group_id, 102, user.id, settings.spletni_channel_id, [101]
			)

			assert "chat_member" in dispatcher.resolve_used_update_types()
			assert session.membership_checks == 1
			membership_event = ChatMemberUpdated(
				chat=Chat(id=settings.spletni_channel_id, type="channel"),
				from_user=user,
				date=datetime.now(UTC),
				old_chat_member=ChatMemberMember(user=user),
				new_chat_member=ChatMemberLeft(user=user),
			)
			await dispatcher.feed_update(bot, Update(update_id=32, chat_member=membership_event))
			await dispatcher.feed_update(bot, Update(update_id=33, message=message(33, "/start")))
			assert session.messages[-1].text.startswith("Подпишитесь")
			assert session.membership_checks == 1

	asyncio.run(scenario())
