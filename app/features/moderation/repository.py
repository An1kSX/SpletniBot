from asyncpg import Connection, Pool, Record


class ModerationRepository:
	def __init__(self, pool: Pool):
		self.pool = pool

	async def add(
		self,
		connection: Connection,
		author_id: int,
		message_id: int,
		caption: str,
		entities_json: str,
		reply_id: int | None,
		category: str,
		*,
		media_group_id: str | None,
		album_json: str,
	) -> int | None:
		return await connection.fetchval(
			"""
			INSERT INTO media_submissions
				(author_id, source_message_id, caption, caption_entities, reply_message_id, category,
				 source_media_group_id, media_album)
			VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
			ON CONFLICT DO NOTHING
			RETURNING id
			""",
			author_id,
			message_id,
			caption,
			entities_json,
			reply_id,
			category,
			media_group_id,
			album_json,
		)

	async def link_preview(
		self, connection: Connection, submission_id: int, message_id: int, album_ids: list[int]
	) -> None:
		await connection.execute(
			"UPDATE media_submissions SET moderation_message_id = $2, moderation_album_ids = $3 WHERE id = $1",
			submission_id,
			message_id,
			album_ids,
		)

	async def lock(self, connection: Connection, submission_id: int, preview_id: int) -> Record | None:
		return await connection.fetchrow(
			"""
			SELECT author_id, caption, caption_entities, reply_message_id, category, status,
			       media_album, moderation_album_ids
			FROM media_submissions
			WHERE id = $1 AND moderation_message_id = $2
			FOR UPDATE
			""",
			submission_id,
			preview_id,
		)

	async def resolve(self, connection: Connection, submission_id: int, approve: bool) -> None:
		await connection.execute(
			"UPDATE media_submissions SET status = $2 WHERE id = $1",
			submission_id,
			"approved" if approve else "rejected",
		)
