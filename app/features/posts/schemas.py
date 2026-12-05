from dataclasses import dataclass
from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InputMediaPhoto, InputMediaVideo

type AlbumMedia = InputMediaPhoto | InputMediaVideo


class PostCategory(StrEnum):
	GOSSIP = "gossip"
	HELP = "help"
	RECOGNITION = "recognition"


class PostDraft(StatesGroup):
	help = State()
	recognition = State()


class PostAction(CallbackData, prefix="post_action"):
	ban: bool


@dataclass(frozen=True, slots=True)
class PublishedPost:
	author_id: int
	channel_id: int
	channel_message_ids: list[int]
	is_deleted: bool

	@property
	def url(self) -> str | None:
		if self.is_deleted:
			return None
		channel = str(self.channel_id).removeprefix("-100")
		return f"https://t.me/c/{channel}/{self.channel_message_ids[0]}"


CATEGORIES = {PostDraft.help.state: PostCategory.HELP, PostDraft.recognition.state: PostCategory.RECOGNITION}
