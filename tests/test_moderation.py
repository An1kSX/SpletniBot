import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteMessages
from aiogram.types import MessageId
from asyncpg import Connection, Pool

from app.core import Settings
from app.features.accounts import Account, AccountRepository, Role
from app.features.admin import AdminRepository
from app.features.moderation import ModerationRepository, ModerationService
from app.features.moderation.schemas import MediaDecision
from app.features.posts import PostLimits, PostRepository, PostService
from app.features.posts.schemas import PublishedPost


@pytest.fixture
def moderation():
	settings = Settings(
		bot_token="123456:TEST", spletni_channel_id=-100123, secret_channel_id=-100124, admin_group_id=-100125
	)
	connection = MagicMock(spec=Connection)
	pool = MagicMock(spec=Pool)
	pool.acquire.return_value.__aenter__.return_value = connection
	posts = AsyncMock(spec=PostRepository)
	posts.pool = pool
	submissions = AsyncMock(spec=ModerationRepository)
	submissions.pool = pool
	accounts = AsyncMock(spec=AccountRepository)
	return ModerationService(
		submissions, accounts, PostService(settings, posts, AsyncMock(spec=PostLimits))
	), connection


def test_approving_an_album_retains_its_preview_and_links_every_channel_message(moderation):
	service, connection = moderation
	bot = AsyncMock(spec=Bot)
	bot.send_media_group.return_value = [MessageId(message_id=41), MessageId(message_id=42)]
	service.accounts.get.return_value = Account(7, "Автор", None, "User", None, Role.USER, True, False)
	post_repository = service.posts.repository
	post_repository.lock_publication.return_value = PublishedPost(7, -100123, [41, 42], False)
	submission = {
		"author_id": 7,
		"caption": "Фото",
		"caption_entities": "[]",
		"category": "gossip",
		"reply_message_id": None,
		"status": "pending",
		"media_album": '[{"type":"photo","media":"one"},{"type":"photo","media":"two"}]',
	}
	service.repository.lock.side_effect = [submission, {**submission, "status": "approved"}]
	decision = MediaDecision(submission_id=1, approve=True)

	async def scenario():
		assert await service.resolve(bot, 50, decision) == ([], "")
		assert await service.resolve(bot, 50, decision) == ([], "")

	asyncio.run(scenario())
	bot.send_media_group.assert_awaited_once()
	bot.delete_messages.assert_not_awaited()
	post_repository.link_publication.assert_awaited_once_with(-100125, 50, 7, -100123, [41, 42], connection)
	markup = bot.edit_message_reply_markup.await_args.kwargs["reply_markup"]
	assert markup.inline_keyboard[0][0].url == "https://t.me/c/123/41"
	assert [button.text for button in markup.inline_keyboard[1]] == ["Удалить", "Забанить"]


def test_delete_preserves_the_preview_and_ban_works_after_delete(moderation):
	service, connection = moderation
	bot = AsyncMock(spec=Bot)
	admin = AsyncMock(spec=AdminRepository)
	admin.ban.return_value = True
	post = PublishedPost(7, -100123, [41, 42], False)
	post_repository = service.posts.repository
	post_repository.lock_publication.side_effect = [post, replace(post, is_deleted=True), post]

	async def scenario():
		assert await service.remove_publication(bot, -100125, 50, admin, ban=False) == ""
		bot.delete_messages.assert_awaited_once_with(-100123, [41, 42])
		post_repository.mark_deleted.assert_awaited_once_with(connection, -100125, 50)
		admin.ban.assert_not_awaited()

		assert await service.remove_publication(bot, -100125, 50, admin, ban=True) == ""
		bot.delete_messages.assert_awaited_once()
		admin.ban.assert_awaited_once_with(7, connection, allow_existing=True)

		assert await service.remove_publication(bot, -100125, 51, admin, ban=True) == ""
		assert bot.delete_messages.await_count == 2
		post_repository.mark_deleted.assert_awaited_with(connection, -100125, 51)

	asyncio.run(scenario())


def test_failed_channel_deletion_rolls_back_the_ban(moderation):
	service, connection = moderation
	bot = AsyncMock(spec=Bot)
	admin = AsyncMock(spec=AdminRepository)
	admin.ban.return_value = True
	post_repository = service.posts.repository
	post_repository.lock_publication.return_value = PublishedPost(7, -100123, [41, 42], False)
	failure = TelegramBadRequest(DeleteMessages(chat_id=-100123, message_ids=[41, 42]), "message can't be deleted")
	bot.delete_messages.side_effect = failure

	with pytest.raises(TelegramBadRequest):
		asyncio.run(service.remove_publication(bot, -100125, 50, admin, ban=True))

	admin.ban.assert_awaited_once_with(7, connection, allow_existing=True)
	post_repository.mark_deleted.assert_not_awaited()
	assert connection.transaction.return_value.__aexit__.await_args.args[1] is failure
