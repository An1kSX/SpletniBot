import asyncio
import sys
from logging.config import dictConfig

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatType
from aiogram.fsm.storage.base import DefaultKeyBuilder
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis

from app.core import Settings, database_pool, initialize_database, logging_config
from app.features.accounts import (
	AccountAccessMiddleware,
	AccountRepository,
	AccountService,
	ChannelMembership,
	membership_router,
)
from app.features.accounts import router as accounts_router
from app.features.admin import AdminRepository, BroadcastService
from app.features.admin import group_router as admin_groups
from app.features.admin import private_router as admin_private
from app.features.moderation import AlbumMiddleware, ModerationRepository, ModerationService
from app.features.moderation import group_router as moderation_groups
from app.features.moderation import private_router as moderation_private
from app.features.posts import PostLimits, PostRepository, PostService
from app.features.posts import router as posts_router
from app.features.reports import ReportRepository, ReportService
from app.features.reports import group_router as reports_group
from app.features.reports import private_router as reports_private


def create_dispatcher(storage: RedisStorage) -> Dispatcher:
	dispatcher = Dispatcher(storage=storage, events_isolation=storage.create_isolation(lock_kwargs={"timeout": 120}))

	update_middleware = dispatcher.update.outer_middleware
	update_middleware.unregister(dispatcher.fsm)
	update_middleware(AlbumMiddleware())
	update_middleware(dispatcher.fsm)

	private = Router(name="private")
	private.message.filter(F.chat.type == ChatType.PRIVATE)
	private.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

	private.message.middleware(AccountAccessMiddleware())
	private.callback_query.middleware(AccountAccessMiddleware())
	private.include_routers(accounts_router, admin_private, moderation_private, reports_private, posts_router)

	groups = Router(name="groups")
	groups.message.filter(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
	groups.callback_query.filter(F.message.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
	groups.include_routers(moderation_groups, reports_group, admin_groups)

	dispatcher.include_routers(private, groups, membership_router)
	return dispatcher


async def main() -> None:
	settings = Settings()
	dictConfig(logging_config(settings.log_level))

	async with (
		database_pool(settings) as pool,
		Bot(token=settings.bot_token.get_secret_value()) as bot,
		Redis.from_url(settings.redis_dsn, socket_connect_timeout=5, socket_timeout=5) as redis,
	):
		await initialize_database(pool)
		await redis.ping()

		storage = RedisStorage(
			redis=redis,
			key_builder=DefaultKeyBuilder(prefix="spletni:fsm", with_bot_id=True),
		)

		accounts = AccountRepository(pool)
		posts = PostService(settings, PostRepository(pool), PostLimits(redis, bot.id))
		admin = AdminRepository(pool)

		dispatcher = create_dispatcher(storage)
		membership = ChannelMembership(redis, settings.spletni_channel_id)
		try:
			await dispatcher.start_polling(
				bot,
				close_bot_session=False,
				settings=settings,
				accounts=AccountService(accounts, settings, membership),
				posts=posts,
				admin=admin,
				moderation=ModerationService(ModerationRepository(pool), accounts, posts),
				reports=ReportService(ReportRepository(pool), settings),
				broadcast=BroadcastService(admin, premium_emoji=settings.telegram_premium_emoji),
			)
		finally:
			await membership.close()


if __name__ == "__main__":
	if sys.platform == "linux":
		import uvloop

		uvloop.run(main())
	else:
		asyncio.run(main())
