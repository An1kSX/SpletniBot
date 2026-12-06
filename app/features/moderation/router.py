import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from asyncpg import PostgresError

from app.core import Settings
from app.features.accounts import Account, AccountService, main_keyboard
from app.features.admin import AdminRepository
from app.features.posts import CATEGORIES, PostAction, PostCategory, PostDraft

from .schemas import MediaDecision
from .service import ModerationService

private_router = Router(name="media_submissions")
group_router = Router(name="media_moderation")
logger = logging.getLogger(__name__)


@private_router.message(StateFilter(None, PostDraft), F.photo | F.video | F.animation)
async def submit_media(
	message: Message,
	state: FSMContext,
	bot: Bot,
	account: Account,
	settings: Settings,
	moderation: ModerationService,
	media_album: list[Message] | None = None,
) -> None:
	category = CATEGORIES.get(await state.get_state(), PostCategory.GOSSIP)

	try:
		error = await moderation.submit(bot, message, account, category, media_album)
	except TelegramAPIError:
		logger.exception("Could not queue media from Telegram user %s", account.id)
		error = "Не удалось отправить медиа на проверку. Попробуйте позже"

	if error is None:
		return
	if error:
		await message.answer(error)
		return

	await state.clear()
	await message.answer(
		"Медиа отправлено на проверку", reply_markup=main_keyboard(account.role, settings.telegram_premium_emoji)
	)


@group_router.callback_query(MediaDecision.filter())
async def moderate_media(
	callback: CallbackQuery,
	callback_data: MediaDecision,
	bot: Bot,
	settings: Settings,
	accounts: AccountService,
	moderation: ModerationService,
) -> None:
	message = callback.message
	if (
		not isinstance(message, Message)
		or message.chat.id != settings.admin_group_id
		or not await accounts.can_moderate(callback.from_user.id)
	):
		await callback.answer("Доступ к модерации закрыт", show_alert=True)
		return

	try:
		preview_ids, error = await moderation.resolve(bot, message.message_id, callback_data)
	except (TelegramAPIError, PostgresError):
		logger.exception("Could not resolve media submission %s", callback_data.submission_id)
		await callback.answer("Не удалось обработать медиа. Попробуйте ещё раз", show_alert=True)
		return

	if preview_ids:
		try:
			await bot.delete_messages(message.chat.id, preview_ids)
		except TelegramAPIError:
			logger.exception("Could not remove media preview %s", message.message_id)
			await callback.answer("Решение сохранено. Не удалось убрать предпросмотр", show_alert=True)
			return

	if error:
		await callback.answer(error, show_alert=True)
		return

	await callback.answer("Опубликовано" if callback_data.approve else "Отклонено")


@group_router.callback_query(PostAction.filter())
async def moderate_publication(
	callback: CallbackQuery,
	callback_data: PostAction,
	bot: Bot,
	settings: Settings,
	accounts: AccountService,
	admin: AdminRepository,
	moderation: ModerationService,
) -> None:
	message = callback.message
	if (
		not isinstance(message, Message)
		or message.chat.id != settings.admin_group_id
		or not await accounts.can_moderate(callback.from_user.id)
	):
		await callback.answer("Доступ к модерации закрыт", show_alert=True)
		return

	try:
		error = await moderation.remove_publication(
			bot, message.chat.id, message.message_id, admin, ban=callback_data.ban
		)
	except (TelegramAPIError, PostgresError):
		logger.exception("Could not remove publication linked to moderation message %s", message.message_id)
		await callback.answer("Не удалось удалить публикацию. Попробуйте ещё раз", show_alert=True)
		return

	if error:
		await callback.answer(error, show_alert=True)
		return

	await callback.answer("Публикация удалена, автор заблокирован" if callback_data.ban else "Публикация удалена")
	try:
		await moderation.refresh_keyboard(bot, message.chat.id, message.message_id)
	except (TelegramAPIError, PostgresError):
		logger.exception("Could not update publication controls for moderation message %s", message.message_id)
