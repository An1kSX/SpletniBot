from typing import Literal

from pydantic import Field, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from .paths import ENV_FILE


class DatabaseSettings(BaseSettings):
	model_config = SettingsConfigDict(
		env_file=ENV_FILE, env_file_encoding="utf-8", env_ignore_empty=True, extra="ignore"
	)

	postgres_host: str = "db"
	postgres_port: int = 5432
	postgres_db: str = "spletni"
	postgres_user: str = "bot"
	postgres_password: SecretStr = SecretStr("")


class Settings(DatabaseSettings):
	bot_token: SecretStr
	spletni_channel_id: int
	spletni_channel_url: str = ""
	admin_group_id: int
	secret_channel_id: int
	superadmin_ids: tuple[PositiveInt, ...] = ()
	discussion_group_id: int | None = None
	telegram_premium_emoji: bool = False

	redis_host: str = "redis"
	redis_port: int = 6379
	redis_url: SecretStr | None = None

	flood_limit: int = Field(default=2, ge=1)
	flood_window_seconds: int = Field(default=5, ge=1)
	audio_daily_limit: int = Field(default=3, ge=1)

	log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

	@property
	def redis_dsn(self) -> str:
		if self.redis_url is not None:
			return self.redis_url.get_secret_value()
		return f"redis://{self.redis_host}:{self.redis_port}/0"

	@property
	def reply_url(self) -> str:
		channel_id = str(self.spletni_channel_id).removeprefix("-100")
		return f"https://t.me/c/{channel_id}/"
