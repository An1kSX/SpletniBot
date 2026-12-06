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


@pytest.fixture
def submission():
	return {
		"author_id": 7,
		"caption": "Фото",
		"caption_entities": "[]",
		"category": "gossip",
		"reply_message_id": None,
		"status": "pending",
		"media_album": "[]",
		"moderation_album_ids": [],
	}


@pytest.mark.parametrize("album", [False, True], ids=["single", "album"])
def test_approving_media_publishes_to_the_main_channel_and_removes_the_preview(moderation, submission, album):
	service, connection = moderation
	bot = AsyncMock(spec=Bot)
	bot.copy_message.return_value = MessageId(message_id=41)
	bot.send_media_group.return_value = [MessageId(message_id=41), MessageId(message_id=42)]
	service.accounts.get.return_value = Account(7, "Автор", None, "User", None, Role.USER, True, False)
	if album:
		submission["media_album"] = '[{"type":"photo","media":"one"},{"type":"photo","media":"two"}]'
		submission["moderation_album_ids"] = [48, 49]

	preview_ids = [*submission["moderation_album_ids"], 50]
	service.repository.lock.side_effect = [submission, {**submission, "status": "approved"}]
	decision = MediaDecision(submission_id=1, approve=True)

	async def scenario():
		assert await service.resolve(bot, 50, decision) == (preview_ids, "")
		assert await service.resolve(bot, 50, decision) == (preview_ids, "Медиа уже обработано")

	asyncio.run(scenario())
	if album:
		bot.send_media_group.assert_awaited_once()
		assert bot.send_media_group.await_args.args[0] == -100123
		bot.copy_message.assert_not_awaited()
	else:
		bot.copy_message.assert_awaited_once()
		assert bot.copy_message.await_args.args == (-100123, -100125, 50)
		bot.send_media_group.assert_not_awaited()

	service.repository.resolve.assert_awaited_once_with(connection, 1, True)
	service.posts.repository.link_publication.assert_not_awaited()
	bot.send_message.assert_not_awaited()
	bot.edit_message_reply_markup.assert_not_awaited()


def test_rejecting_media_only_removes_its_preview(moderation, submission):
	service, connection = moderation
	bot = AsyncMock(spec=Bot)
	submission["moderation_album_ids"] = [48, 49]
	service.repository.lock.side_effect = [submission, {**submission, "status": "rejected"}]
	decision = MediaDecision(submission_id=1, approve=False)

	async def scenario():
		assert await service.resolve(bot, 50, decision) == ([48, 49, 50], "")
		assert await service.resolve(bot, 50, decision) == ([48, 49, 50], "Медиа уже обработано")

	asyncio.run(scenario())
	service.repository.resolve.assert_awaited_once_with(connection, 1, False)
	bot.send_message.assert_not_awaited()
	bot.copy_message.assert_not_awaited()
	bot.send_media_group.assert_not_awaited()


def test_failed_approval_discards_the_publication(moderation, submission):
	service, connection = moderation
	bot = AsyncMock(spec=Bot)
	bot.copy_message.return_value = MessageId(message_id=41)
	service.accounts.get.return_value = Account(7, "Автор", None, "User", None, Role.USER, True, False)
	service.repository.lock.return_value = submission
	service.repository.resolve.side_effect = RuntimeError("Could not save decision")

	with pytest.raises(RuntimeError, match="Could not save decision"):
		asyncio.run(service.resolve(bot, 50, MediaDecision(submission_id=1, approve=True)))

	bot.delete_messages.assert_awaited_once_with(-100123, [41])
	assert connection.transaction.return_value.__aexit__.await_args.args[0] is RuntimeError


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
