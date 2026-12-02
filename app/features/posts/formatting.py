import re

from aiogram.types import MessageEntity

from .schemas import PostCategory


def utf16_length(text: str) -> int:
	return len(text.encode("utf-16-le")) // 2


def with_sender_id(
	text: str, entities: list[MessageEntity] | None, sender_id: int, *, separator: str = "\n"
) -> tuple[str, list[MessageEntity]]:
	prefix = f"{text}{separator if text else ''}ID: "
	value = str(sender_id)
	return prefix + value, [
		*(entities or []),
		MessageEntity(type="code", offset=utf16_length(prefix), length=len(value)),
	]


def compose_text(
	text: str,
	entities: list[MessageEntity] | None,
	*,
	remove: int = 0,
	prefix: str = "",
	suffix: str = "",
) -> tuple[str, list[MessageEntity]]:
	removed_units = utf16_length(text[:remove])
	prefix_units = utf16_length(prefix)
	adjusted = []

	for entity in entities or []:
		start = max(entity.offset, removed_units)
		end = entity.offset + entity.length
		if end > start:
			adjusted.append(
				entity.model_copy(update={"offset": start - removed_units + prefix_units, "length": end - start})
			)

	return prefix + text[remove:] + suffix, adjusted


def extract_reply(
	text: str, entities: list[MessageEntity] | None, reply_url: str
) -> tuple[str, list[MessageEntity], int | None]:
	match = re.match(rf"{re.escape(reply_url)}([1-9][0-9]{{0,9}})(?:\s+|$)", text)
	if match is None or int(match[1]) > 2**31 - 1:
		return text, entities or [], None

	body, shifted = compose_text(text, entities, remove=match.end())
	return body, shifted, int(match[1])


def format_post(
	text: str, entities: list[MessageEntity] | None, category: PostCategory, signature: str
) -> tuple[str, list[MessageEntity]]:
	prefix, suffix = {
		PostCategory.GOSSIP: ("", f"\n{signature}"),
		PostCategory.HELP: ("❗️❗️❗️❗️\n", f"\n\n#НужнаПомощь\n😭{signature}😭"),
		PostCategory.RECOGNITION: ("", f"\n\n#Признание\n💌{signature}💌"),
	}[category]
	return compose_text(text, entities, prefix=prefix, suffix=suffix)


def format_media_caption(
	caption: str, entities: list[MessageEntity] | None, category: PostCategory, signature: str
) -> tuple[str, list[MessageEntity]]:
	output, formatted = format_post(caption, entities, category, signature)
	if not caption and category == PostCategory.GOSSIP:
		output = output.lstrip("\n")
	return output, formatted
