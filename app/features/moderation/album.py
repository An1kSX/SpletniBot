import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import Update


@dataclass(slots=True)
class PendingAlbum:
	updates: dict[int, Update] = field(default_factory=dict)
	changed: asyncio.Event = field(default_factory=asyncio.Event)
	done: asyncio.Event = field(default_factory=asyncio.Event)


class AlbumMiddleware(BaseMiddleware):
	def __init__(self, delay: float = 1.0):
		self.delay = delay
		self.pending: dict[tuple[int, int], dict[str, PendingAlbum]] = {}

	async def __call__(
		self,
		handler: Callable[[Update, dict[str, Any]], Awaitable[Any]],
		event: Update,
		data: dict[str, Any],
	) -> Any:
		message = event.message
		if message is None or message.chat.type != ChatType.PRIVATE:
			return await handler(event, data)

		chat_key = (data["bot"].id, message.chat.id)
		group_id = message.media_group_id
		if group_id is None or not (message.photo or message.video):
			for album in tuple(self.pending.get(chat_key, {}).values()):
				await album.done.wait()

			return await handler(event, data)

		chat_albums = self.pending.setdefault(chat_key, {})
		album = chat_albums.get(group_id)
		if album is not None:
			if message.message_id not in album.updates:
				album.updates[message.message_id] = event
				album.changed.set()
			return

		previous = next(reversed(chat_albums.values()), None)
		album = PendingAlbum({message.message_id: event})
		chat_albums[group_id] = album

		try:
			while len(album.updates) < 10:
				try:
					await asyncio.wait_for(album.changed.wait(), timeout=self.delay)
				except TimeoutError:
					break
				album.changed.clear()

			if previous is not None:
				await previous.done.wait()

			updates = [album.updates[message_id] for message_id in sorted(album.updates)]
			data["media_album"] = [update.message for update in updates]
			return await handler(updates[0], data)
		finally:
			del chat_albums[group_id]
			if not chat_albums:
				del self.pending[chat_key]

			album.done.set()
