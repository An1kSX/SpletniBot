from asyncpg import Connection, Pool

from .schemas import PostLink, ReportCard, ReportReason, ReportStatus


class ReportRepository:
	def __init__(self, pool: Pool):
		self.pool = pool

	async def add(
		self, connection: Connection, reporter_id: int, channel_id: int, post: PostLink, reason: ReportReason
	) -> int | None:
		return await connection.fetchval(
			"""
			INSERT INTO post_reports (reporter_id, channel_id, post_message_id, post_url, reason)
			VALUES ($1, $2, $3, $4, $5)
			ON CONFLICT (reporter_id, channel_id, post_message_id) DO NOTHING
			RETURNING id
			""",
			reporter_id,
			channel_id,
			post.message_id,
			post.url,
			reason.value,
		)

	async def link_card(self, connection: Connection, report_id: int, chat_id: int, message_id: int) -> None:
		await connection.execute(
			"UPDATE post_reports SET moderation_chat_id = $2, moderation_message_id = $3 WHERE id = $1",
			report_id,
			chat_id,
			message_id,
		)

	async def resolve(
		self, report_id: int, chat_id: int, message_id: int, moderator_id: int, status: ReportStatus
	) -> ReportCard | None:
		row = await self.pool.fetchrow(
			"""
			UPDATE post_reports
			SET status = $5, resolved_by = $4, resolved_at = now()
			WHERE id = $1 AND moderation_chat_id = $2 AND moderation_message_id = $3 AND status = 'pending'
			RETURNING id, post_url, reason, status
			""",
			report_id,
			chat_id,
			message_id,
			moderator_id,
			status.value,
		)
		if row is None:
			return None

		return ReportCard(row["id"], row["post_url"], ReportReason(row["reason"]), ReportStatus(row["status"]))
