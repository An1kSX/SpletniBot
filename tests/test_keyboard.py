from app.features.accounts import Role, main_keyboard
from app.features.accounts.texts import rules_message
from app.features.admin.keyboard import advanced_keyboard
from app.features.moderation.keyboard import moderation_keyboard
from app.features.moderation.schemas import MediaDecision


def test_colors_and_regular_emoji_work_without_premium():
	help_button, recognition = main_keyboard(Role.USER).keyboard[0]
	assert help_button.text == "Помощь🆘"
	assert recognition.text == "Признание❤️"
	assert help_button.icon_custom_emoji_id is None
	assert help_button.style == "primary"

	text, entities = rules_message(False).render()
	assert text.startswith("🗒 Правила сообщений")
	assert all(entity.type == "bold" for entity in entities)


def test_moderation_buttons_keep_callback_data_with_premium_icons():
	buttons = moderation_keyboard(42, premium_emoji=True).inline_keyboard[0]
	assert [button.style for button in buttons] == ["danger", "success"]
	assert [button.icon_custom_emoji_id for button in buttons] == [
		"5472248313216510573",
		"5471971386610166394",
	]
	assert [MediaDecision.unpack(button.callback_data) for button in buttons] == [
		MediaDecision(submission_id=42, approve=False),
		MediaDecision(submission_id=42, approve=True),
	]
	demote = advanced_keyboard(Role.SUPERADMIN, premium_emoji=True).keyboard[0][0]
	assert demote.icon_custom_emoji_id == buttons[0].icon_custom_emoji_id
