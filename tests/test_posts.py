import asyncio

from aiogram.types import MessageEntity
from fakeredis.aioredis import FakeRedis

from app.features.posts import PostCategory, PostLimits, extract_reply, utf16_length, with_sender_id
from app.features.posts.formatting import format_post


def test_reply_and_help_category_preserve_utf16_offsets():
	url = "https://t.me/c/123/"
	link = url + "42\n"
	text = link + "🙂 Помогите"
	entity = MessageEntity(type="bold", offset=utf16_length(link + "🙂 "), length=8)

	body, entities, reply_id = extract_reply(text, [entity], url)
	reformatted, shifted = format_post(body, entities, PostCategory.HELP, "№20")

	assert reply_id == 42
	assert body == "🙂 Помогите"
	assert reformatted.endswith("\n\n#НужнаПомощь\n😭№20😭")
	assert shifted[0].offset == utf16_length("❗️❗️❗️❗️\n🙂 ")
	assert entity.offset == utf16_length(link + "🙂 ")


def test_flood_limit_is_atomic_and_expires():
	async def scenario():
		async with FakeRedis() as redis:
			limits = PostLimits(redis, bot_id=123)
			results = await asyncio.gather(*(limits.allows("posts", 42, 2, 5) for _ in range(5)))

			assert results.count(True) == 2
			assert 0 < await redis.ttl("spletni:123:limit:posts:42") <= 5
			assert await limits.allows("audio", 42, 3, 3600)
			await limits.refund("audio", 42)
			assert await redis.get("spletni:123:limit:audio:42") == b"0"
			assert await limits.allows("posts", 43, 2, 5)

	asyncio.run(scenario())


def test_sender_id_is_code_and_keeps_existing_entities():
	text = "🙂 Bold"
	bold = MessageEntity(type="bold", offset=3, length=4)
	preview, entities = with_sender_id(text, [bold], 123456, separator="\n\n")

	assert preview == f"{text}\n\nID: 123456"
	assert entities[0] == bold
	assert entities[1] == MessageEntity(type="code", offset=utf16_length(f"{text}\n\nID: "), length=6)
