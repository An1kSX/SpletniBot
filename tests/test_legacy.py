import pytest

from app.features.accounts import Role
from app.features.legacy.service import load_snapshot


def test_legacy_export_imports_roles_bans_and_duplicate_nicknames(tmp_path):
	(tmp_path / "users.csv").write_text(
		"id,nickname,username,first_name,is_banned\n12,Старый,person,User,1\n13,splt_user,,Second,0\n",
		encoding="utf-8",
	)
	(tmp_path / "admins.csv").write_text("id,nickname,superadmin\n26,Старый,1\n", encoding="utf-8")
	(tmp_path / "bot_settings.csv").write_text("is_working\n1\n", encoding="utf-8")

	with pytest.raises(ValueError, match="--next-post-number"):
		load_snapshot(tmp_path, None)

	snapshot = load_snapshot(tmp_path, 42)
	user, anonymous, admin = snapshot.accounts
	assert snapshot.next_post_number == 42
	assert snapshot.is_working
	assert user.banned
	assert anonymous.nickname is None
	assert admin.role == Role.SUPERADMIN
	assert admin.nickname == user.nickname
