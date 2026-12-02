import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.core import Settings, reply_keyboard
from app.features.accounts import CANCEL, REPORT, Account, AccountService, main_keyboard

from .keyboard import reason_keyboard, report_keyboard
from .schemas import PostLink, ReportDecision, ReportDraft, ReportReasonChoice, ReportStatus
from .service import ReportService

private_router = Router(name="reports")
group_router = Router(name="report_moderation")
logger = logging.getLogger(__name__)


@private_router.message(Command("report"))
@private_router.message(StateFilter(None), F.text.in_(REPORT.labels))
async def start_report(message: Message, state: FSMContext, settings: Settings) -> None:
	await state.clear()
	await state.set_state(ReportDraft.link)

	await message.answer(
		"Пришлите ссылку на публикацию из канала Сплетен",
		reply_markup=reply_keyboard((CANCEL,), premium_emoji=settings.telegram_premium_emoji),
	)


@private_router.message(StateFilter(ReportDraft), F.text)
async def receive_link(message: Message, state: FSMContext, bot: Bot, reports: ReportService) -> None:
	try:
		post = await reports.post_link(bot, message.text)
	except TelegramAPIError:
		logger.exception("Could not verify channel for post report")
		await message.answer("Не удалось проверить ссылку. Попробуйте ещё раз")
		return

	if post is None:
		await message.answer("Скопируйте ссылку прямо из нужной публикации в канале Сплетен и пришлите её сюда")
		return

	await state.set_data({"post_id": post.message_id, "post_url": post.url})
	await state.set_state(ReportDraft.reason)
	await message.answer("Выберите причину жалобы", reply_markup=reason_keyboard(post.message_id))


@private_router.callback_query(ReportReasonChoice.filter())
async def send_report(
	callback: CallbackQuery,
	callback_data: ReportReasonChoice,
	state: FSMContext,
	bot: Bot,
	account: Account,
	settings: Settings,
	reports: ReportService,
) -> None:
	data = await state.get_data()
	message = callback.message
	if (
		not isinstance(message, Message)
		or await state.get_state() != ReportDraft.reason.state
		or data.get("post_id") != callback_data.post_id
	):
		await callback.answer("Начните новую жалобу через /report", show_alert=True)
		return

	post = PostLink(callback_data.post_id, data["post_url"])
	try:
		created = await reports.submit(bot, account.id, post, callback_data.reason)
	except TelegramAPIError:
		logger.exception("Could not send report for post %s", post.message_id)
		await callback.answer("Проверьте, что публикация ещё доступна, или попробуйте позже", show_alert=True)
		return

	await state.clear()
	await callback.answer()

	try:
		await message.edit_reply_markup()
	except TelegramAPIError:
		logger.exception("Could not clear report options from message %s", message.message_id)

	text = "Жалоба отправлена модераторам" if created else "Вы уже отправляли жалобу на эту публикацию"
	await message.answer(text, reply_markup=main_keyboard(account.role, settings.telegram_premium_emoji))


@group_router.callback_query(ReportDecision.filter())
async def resolve_report(
	callback: CallbackQuery,
	callback_data: ReportDecision,
	settings: Settings,
	accounts: AccountService,
	reports: ReportService,
) -> None:
	message = callback.message
	if (
		not isinstance(message, Message)
		or message.chat.id != settings.admin_group_id
		or not await accounts.can_moderate(callback.from_user.id)
	):
		await callback.answer("Доступ к модерации закрыт", show_alert=True)
		return

	status = ReportStatus.ACCEPTED if callback_data.accept else ReportStatus.DISMISSED
	card = await reports.repository.resolve(
		callback_data.report_id, message.chat.id, message.message_id, callback.from_user.id, status
	)
	if card is None:
		await callback.answer("Жалоба уже рассмотрена", show_alert=True)
		return

	await callback.answer(f"Жалоба {card.status.label.lower()}")

	try:
		await message.edit_text(card.text, reply_markup=report_keyboard(card, settings.telegram_premium_emoji))
	except TelegramAPIError:
		logger.exception("Could not update report card %s", card.id)
