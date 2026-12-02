from aiogram.utils.formatting import Bold, CustomEmoji, Text

NICKNAME_RULES_TEXT = """1. Никнейм не должен никого оскорблять
2. Нельзя выдавать себя за другого студента или преподавателя
3. Можно использовать буквы, цифры, пробелы, дефисы и подчёркивания
4. В никнейме должно быть не меньше 3 букв и не больше 16 символов"""

RULES_TEXT = """1. Запрещено оскорблять студентов и преподавателей
2. Запрещены флуд и спам
3. Реклама требует одобрения администрации Сплетен
4. Общение только на русском и английском языках
5. Запрещено обращаться к администрации, чтобы узнать авторов сообщений"""


def rules_heading(title: str, premium_emoji: bool) -> Text:
	icon = CustomEmoji("🗒", custom_emoji_id="5456433487718390163") if premium_emoji else "🗒"
	return Text(icon, " ", Bold(title), "\n\n")


def nickname_rules_message(premium_emoji: bool) -> Text:
	return Text(rules_heading("Правила никнеймов", premium_emoji), NICKNAME_RULES_TEXT)


def rules_message(premium_emoji: bool) -> Text:
	return Text(
		rules_heading("Правила сообщений", premium_emoji),
		RULES_TEXT,
		"\n\n",
		nickname_rules_message(premium_emoji),
		"\n\n",
		Bold("Нарушение правил может привести к блокировке"),
	)
