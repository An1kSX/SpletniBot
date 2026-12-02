import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from redis.exceptions import RedisError

from app.core import Settings, reply_keyboard
from app.features.accounts import CANCEL, HELP, RECOGNITION, Account, main_keyboard

from .formatting import compose_text, extract_reply, utf16_length, with_sender_id
from .schemas import CATEGORIES, PostCategory, PostDraft
from .service import PostService

router = Router(name="posts")
logger = logging.getLogger(__name__)

CONFIRMATIONS = {
	PostCategory.HELP: "Ваша просьба опубликована",
	PostCategory.RECOGNITION: "Ваше признание опубликовано",
}


@router.message(StateFilter(None), F.text.in_(HELP.labels))
async def request_help(message: Message, state: FSMContext, settings: Settings) -> None:
	await state.set_state(PostDraft.help)

	await message.answer(
		"Напишите просьбу о помощи. Она появится в канале с #НужнаПомощь",
		reply_markup=reply_keyboard((CANCEL,), premium_emoji=settings.telegram_premium_emoji),
	)


@router.message(StateFilter(None), F.text.in_(RECOGNITION.labels))
async def request_recognition(message: Message, state: FSMContext, settings: Settings) -> None:
	await state.set_state(PostDraft.recognition)

	await message.answer(
		"Напишите признание. Оно появится в канале с #Признание",
		reply_markup=reply_keyboard((CANCEL,), premium_emoji=settings.telegram_premium_emoji),
	)


@router.message(StateFilter(None, PostDraft), F.audio)
async def send_audio(message: Message, state: FSMContext, bot: Bot, account: Account, posts: PostService) -> None:
	category = CATEGORIES.get(await state.get_state(), PostCategory.GOSSIP)
	caption, entities, reply_id = extract_reply(
		message.caption or "", message.caption_entities, posts.settings.reply_url
	)

	if utf16_length(caption) > 960:
		await message.answer("Сократите подпись к аудио до 960 символов")
		return

	if not await posts.allow_post(account):
		await message.answer("Слишком много сообщений подряд. Подождите несколько секунд")
		return
	if not account.role.is_admin and not await posts.limits.allows(
		"audio", account.id, posts.settings.audio_daily_limit, 24 * 60 * 60
	):
		await message.answer("Достигнут лимит аудио за 24 часа")
		return

	try:
		await posts.publish_media(
			bot, account, message.chat.id, message.message_id, caption, entities, category, reply_id
		)
	except TelegramAPIError:
		logger.exception("Could not publish audio from Telegram user %s", account.id)
		if not account.role.is_admin:
			try:
				await posts.limits.refund("audio", account.id)
			except RedisError:
				logger.exception("Could not restore the audio allowance for Telegram user %s", account.id)

		await message.answer("Не удалось опубликовать аудио. Попробуйте позже")
		return

	caption_preview, preview_entities = with_sender_id("", None, account.id)
	try:
		await bot.copy_message(
			posts.settings.admin_group_id,
			message.chat.id,
			message.message_id,
			caption=caption_preview,
			caption_entities=preview_entities,
		)
	except TelegramAPIError:
		logger.exception("Could not send audio copy for Telegram user %s", account.id)

	if category != PostCategory.GOSSIP:
		await state.clear()
		await message.answer(
			CONFIRMATIONS[category], reply_markup=main_keyboard(account.role, posts.settings.telegram_premium_emoji)
		)


@router.message(StateFilter(None, PostDraft), F.text, ~F.text.startswith("/"))
async def send_text(message: Message, state: FSMContext, bot: Bot, account: Account, posts: PostService) -> None:
	if message.text in {"Предложение💡", "Расписание📆"}:
		await message.answer(
			"Эта кнопка больше недоступна",
			reply_markup=main_keyboard(account.role, posts.settings.telegram_premium_emoji),
		)
		return

	category = CATEGORIES.get(await state.get_state(), PostCategory.GOSSIP)
	text, entities = message.text, message.entities
	as_admin = False

	if account.role.is_admin:
		if text.startswith((".", "!")):
			as_admin = text.startswith("!")
			text, entities = compose_text(text, entities, remove=1)
		elif category == PostCategory.GOSSIP:
			return

	error = await posts.publish_text(bot, message, account, category, text, entities, as_admin=as_admin)
	if error:
		await message.answer(error)
	elif category != PostCategory.GOSSIP:
		await state.clear()
		await message.answer(
			CONFIRMATIONS[category], reply_markup=main_keyboard(account.role, posts.settings.telegram_premium_emoji)
		)
