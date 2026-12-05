CREATE TABLE IF NOT EXISTS roles (
	id INTEGER PRIMARY KEY,
	title TEXT UNIQUE NOT NULL
);

INSERT INTO roles (id, title)
VALUES (1, 'superadmin'), (2, 'admin'), (3, 'user')
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS users (
	telegram_id BIGINT PRIMARY KEY,
	nickname TEXT,
	username TEXT,
	first_name TEXT NOT NULL,
	last_name TEXT,
	role_id INTEGER NOT NULL DEFAULT 3 REFERENCES roles (id),
	accepted_rules BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS users_normalized_nickname ON users (lower(nickname)) WHERE nickname IS NOT NULL;
CREATE INDEX IF NOT EXISTS users_broadcast_recipients ON users (telegram_id) WHERE role_id = 3;

CREATE TABLE IF NOT EXISTS banned (
	user_id BIGINT PRIMARY KEY REFERENCES users (telegram_id) ON DELETE CASCADE,
	banned_at TIMESTAMPTZ,
	reason TEXT
);

CREATE TABLE IF NOT EXISTS bot_settings (
	setting_key TEXT PRIMARY KEY,
	value TEXT NOT NULL
);

INSERT INTO bot_settings (setting_key, value)
VALUES ('is_working', 'True'), ('post_num', '1')
ON CONFLICT (setting_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS media_submissions (
	id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
	author_id BIGINT NOT NULL REFERENCES users (telegram_id),
	source_message_id BIGINT NOT NULL,
	moderation_message_id BIGINT,
	caption TEXT NOT NULL,
	caption_entities JSONB NOT NULL DEFAULT '[]',
	reply_message_id BIGINT,
	category TEXT NOT NULL DEFAULT 'gossip',
	status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
	UNIQUE (author_id, source_message_id)
);

ALTER TABLE media_submissions
	ADD COLUMN IF NOT EXISTS source_media_group_id TEXT,
	ADD COLUMN IF NOT EXISTS media_album JSONB NOT NULL DEFAULT '[]',
	ADD COLUMN IF NOT EXISTS moderation_album_ids BIGINT[] NOT NULL DEFAULT '{}';

CREATE UNIQUE INDEX IF NOT EXISTS media_submissions_author_album
	ON media_submissions (author_id, source_media_group_id) WHERE source_media_group_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS published_posts (
	moderation_chat_id BIGINT NOT NULL,
	moderation_message_id BIGINT NOT NULL,
	author_id BIGINT NOT NULL REFERENCES users (telegram_id),
	channel_id BIGINT NOT NULL,
	channel_message_ids BIGINT[] NOT NULL CHECK (cardinality(channel_message_ids) > 0),
	is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
	PRIMARY KEY (moderation_chat_id, moderation_message_id)
);

CREATE TABLE IF NOT EXISTS post_reports (
	id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
	reporter_id BIGINT NOT NULL REFERENCES users (telegram_id),
	channel_id BIGINT NOT NULL,
	post_message_id BIGINT NOT NULL,
	post_url TEXT NOT NULL,
	reason TEXT NOT NULL,
	moderation_chat_id BIGINT,
	moderation_message_id BIGINT,
	status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'dismissed')),
	created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
	resolved_by BIGINT,
	resolved_at TIMESTAMPTZ,
	UNIQUE (reporter_id, channel_id, post_message_id)
);
