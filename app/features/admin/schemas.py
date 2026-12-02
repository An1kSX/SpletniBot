from aiogram.fsm.state import State, StatesGroup


class AdminPanel(StatesGroup):
	main = State()
	advanced = State()
	ban = State()
	unban = State()
	promote = State()
	demote = State()
	nickname = State()
