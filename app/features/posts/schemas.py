from enum import StrEnum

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


CATEGORIES = {PostDraft.help.state: PostCategory.HELP, PostDraft.recognition.state: PostCategory.RECOGNITION}
