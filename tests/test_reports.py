import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram import Bot

from app.core import Settings
from app.features.reports import ReportRepository, ReportService
from app.features.reports.schemas import PostLink


def test_report_links_accept_only_posts_from_the_configured_channel():
	async def scenario():
		settings = Settings(
			bot_token="123456:TEST", spletni_channel_id=-100123, admin_group_id=-100124, secret_channel_id=-100125
		)
		service = ReportService(AsyncMock(spec=ReportRepository), settings)
		bot = AsyncMock(spec=Bot)
		bot.get_chat.return_value = SimpleNamespace(username="spletni", active_usernames=["SpletniAlias"])

		assert await service.post_link(bot, "t.me/c/123/5?single") == PostLink(5, "https://t.me/c/123/5")
		bot.get_chat.assert_not_awaited()

		assert await service.post_link(bot, "https://t.me/s/SpletniAlias/9") == PostLink(
			9, "https://t.me/spletnialias/9"
		)
		bot.get_chat.assert_awaited_once_with(settings.spletni_channel_id)

		for link in (
			"https://t.me/c/999/1",
			"https://t.me/other/10",
			"https://t.me/c/123/5?comment=6",
			"https://t.me/c/123/2147483648",
			"https://t.me.example.com/c/123/5",
		):
			assert await service.post_link(bot, link) is None

	asyncio.run(scenario())
