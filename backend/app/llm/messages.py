"""Puts a saved chat, with everything that was added to it, into the shape that adapters expect."""

import html
import re
from collections.abc import Mapping, Sequence
from uuid import UUID

from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.attachments import list_attachments, read_contents
from app.db.models import Attachment, User
from app.llm.base import Message

# In bytes, for one request. This server has little memory, and several people can ask at once.
MOST_PHOTO_BYTES = 8 * 1024 * 1024
# No model can read as much as this.
MOST_TEXT_BYTES = 8 * 1024 * 1024

# What looks like the mark at the end of a file or a page, also with other signs in between.
END_MARK = re.compile(r"<(?=[^\w<>]{0,9}/[^\w<>]{0,9}(?:file|page)\b)", re.IGNORECASE)

Contents = Mapping[UUID, str | bytes]


async def choose_contents(
    session: AsyncSession,
    user: User,
    question_ids: Sequence[UUID],
    sees_photos: bool | None,
    most_photos: int,
) -> tuple[dict[UUID, list[Row]], dict[UUID, str | bytes]]:
    """List what was added to these questions, and read as much of it as one request can hold.

    The newest attachments count most. Those that do not fit are left out of the second result.
    """
    attachments = await list_attachments(session, user, question_ids, Attachment.size)
    left = {"photo": MOST_PHOTO_BYTES, "text": MOST_TEXT_BYTES}
    photos_left = 0 if sees_photos is False else most_photos
    chosen = []
    for question_id in reversed(question_ids):
        for row in reversed(attachments.get(question_id, [])):
            is_photo = row.kind == "photo"
            if is_photo and not photos_left:
                continue
            kind = "photo" if is_photo else "text"
            left[kind] -= row.size
            # Once one of them does not fit, the older ones do not fit either.
            if left[kind] >= 0:
                chosen.append(row.id)
                photos_left -= is_photo
    return attachments, await read_contents(session, user, chosen) if chosen else {}


def to_messages(
    earlier: Sequence[Row],
    question_id: UUID,
    question: str,
    attachments: Mapping[UUID, Sequence[Row]],
    contents: Contents,
) -> list[Message]:
    """Put a chat into the shape that providers expect. It ends with the new question."""
    messages: list[Message] = []
    turns = [(turn.id, turn.question, turn.answer) for turn in earlier]
    for turn_id, asked, answer in [*turns, (question_id, question, "")]:
        added = attachments.get(turn_id, ())
        parts = [*(describe(row, contents) for row in added), asked]
        text = "\n\n".join(part for part in parts if part)
        photos = [contents[row.id] for row in added if row.kind == "photo" and row.id in contents]
        if messages and messages[-1]["role"] == "user":
            # The previous question never got an answer. Some models only accept questions
            # and answers in strict alternation, so the two questions become one message.
            messages[-1]["content"] += f"\n\n{text}"
        else:
            messages.append({"role": "user", "content": text})
        if photos:
            messages[-1].setdefault("photos", []).extend(photos)
        if answer:
            messages.append({"role": "assistant", "content": answer})
    return messages


def describe(row: Row, contents: Contents) -> str:
    """Write an attachment as text for the model. A photo that it can see needs no text."""
    content = contents.get(row.id)
    name = to_attribute(row.name)
    if row.kind == "photo":
        if content is not None:
            return ""
        return f'(There was a photo here, named "{name}". It can\'t be shown to you now.)'

    # Whoever wrote the file could otherwise end it early, and go on as if they were the user. They
    # can't know this id. It stays the same, because repeated text costs less at many companies.
    mark_id = str(row.id)[:8]
    if row.kind == "link":
        tag = "page"
        mark = f'<page id="{mark_id}" address="{to_attribute(row.address)}" title="{name}">'
    else:
        tag, mark = "file", f'<file id="{mark_id}" name="{name}">'
    end_mark = f"</{tag} {mark_id}>"
    if content is None:
        return (
            f"{mark}{end_mark}\n(The text of this {tag} is left out, because the chat is too long.)"
        )
    # A model could still fall for a mark without the id.
    text = END_MARK.sub("&lt;", content)
    end = (
        f"\n(Only the first part of this {tag} is here. The rest is left out.)"
        if row.is_cut
        else ""
    )
    return f"{mark}\n{text}\n{end_mark}{end}"


def to_attribute(text: str) -> str:
    """Put a text on one line, without signs that would end the mark around it."""
    return html.escape(" ".join(text.split()))
