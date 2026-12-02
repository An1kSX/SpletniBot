from dataclasses import dataclass
from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.state import State, StatesGroup


class ReportReason(StrEnum):
	HARASSMENT = "harassment"
	SPAM = "spam"
	PERSONAL_DATA = "personal_data"
	OTHER = "other"

	@property
	def label(self) -> str:
		return {
			self.HARASSMENT: "Оскорбления или травля",
			self.SPAM: "Спам или реклама",
			self.PERSONAL_DATA: "Личные данные",
			self.OTHER: "Другое",
		}[self]


class ReportStatus(StrEnum):
	PENDING = "pending"
	ACCEPTED = "accepted"
	DISMISSED = "dismissed"

	@property
	def label(self) -> str:
		return {
			self.PENDING: "На рассмотрении",
			self.ACCEPTED: "Подтверждена",
			self.DISMISSED: "Отклонена",
		}[self]


@dataclass(frozen=True, slots=True)
class PostLink:
	message_id: int
	url: str


@dataclass(frozen=True, slots=True)
class ReportCard:
	id: int
	post_url: str
	reason: ReportReason
	status: ReportStatus = ReportStatus.PENDING

	@property
	def text(self) -> str:
		return f"Жалоба №{self.id}\nПричина: {self.reason.label}\nСтатус: {self.status.label}"


class ReportDraft(StatesGroup):
	link = State()
	reason = State()


class ReportReasonChoice(CallbackData, prefix="report_reason"):
	post_id: int
	reason: ReportReason


class ReportDecision(CallbackData, prefix="report_decision"):
	report_id: int
	accept: bool
