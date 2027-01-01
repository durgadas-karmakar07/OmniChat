"""Reads and writes attachments. Every query in here leaves out those of other users."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Row, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Attachment, Conversation, Message, User
from app.schemas.attachments import NewAttachment

# In bytes, for everything that one user has saved, questions and answers too. All users share one
# small database.
MOST_STORAGE = 50 * 1024 * 1024
# Something that was added to a question but never sent is deleted after this time.
KEEP_UNSENT = timedelta(days=1)

SUMMARY = (
    Attachment.id,
    Attachment.message_id,
    Attachment.kind,
    Attachment.name,
    Attachment.address,
    Attachment.is_cut,
)


class AttachmentNotFound(Exception):
    """The user has no such attachment, or it belongs to another question already."""


async def count_storage(session: AsyncSession, user: User) -> int:
    """Add up how many bytes the attachments and the chats of a user have."""
    attachments = select(func.coalesce(func.sum(Attachment.size), 0)).where(
        Attachment.user_id == user.id
    )
    texts = (
        select(func.coalesce(func.sum(func.octet_length(Message.content)), 0))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user.id)
    )
    return await session.scalar(select(attachments.scalar_subquery() + texts.scalar_subquery()))


async def save_attachment(
    session: AsyncSession, user: User, new: NewAttachment
) -> Attachment | None:
    """Save an attachment until its question is sent. Returns None if there is no room for it."""
    # Several can arrive at once. They wait for each other here, so that each one is counted.
    await session.execute(select(User.id).where(User.id == user.id).with_for_update(key_share=True))
    await session.execute(
        delete(Attachment).where(
            Attachment.user_id == user.id,
            Attachment.message_id.is_(None),
            Attachment.created_at < func.now() - KEEP_UNSENT,
        )
    )
    used = await count_storage(session, user)
    texts = (new.name, new.address or "", new.text or "")
    size = sum(len(text.encode()) for text in texts) + len(new.photo or b"")
    attachment = None
    if used + size <= MOST_STORAGE:
        attachment = Attachment(user_id=user.id, size=size, **new.model_dump())
        session.add(attachment)
    await session.commit()
    return attachment


async def delete_unsent(session: AsyncSession, user: User, attachment_id: UUID) -> bool:
    """Delete an attachment whose question was not sent. Tells whether there was one."""
    deleted = await session.scalar(
        delete(Attachment)
        .where(
            Attachment.id == attachment_id,
            Attachment.user_id == user.id,
            Attachment.message_id.is_(None),
        )
        .returning(Attachment.id)
    )
    await session.commit()
    return deleted is not None


async def read_photo(session: AsyncSession, user: User, attachment_id: UUID) -> bytes | None:
    return await session.scalar(
        select(Attachment.photo).where(
            Attachment.id == attachment_id, Attachment.user_id == user.id
        )
    )


async def attach(
    session: AsyncSession, user: User, question_id: UUID, attachment_ids: Sequence[UUID]
) -> None:
    """Tie attachments to a question, in this order. The caller commits.

    One that is tied to this question already is fine. The browser sends its id once more if it
    never heard that the first try had arrived.
    """
    is_free = or_(Attachment.message_id.is_(None), Attachment.message_id == question_id)
    others = select(func.count()).where(
        Attachment.user_id == user.id,
        Attachment.message_id == question_id,
        Attachment.id.not_in(attachment_ids),
    )
    first = await session.scalar(others) if attachment_ids else 0
    # Two requests can name the same ones in another order. Both lock them in this order first, so
    # the two never wait for each other forever.
    await session.execute(
        select(Attachment.id)
        .where(Attachment.id.in_(attachment_ids), Attachment.user_id == user.id, is_free)
        .order_by(Attachment.id)
        .with_for_update()
    )
    for position, attachment_id in enumerate(attachment_ids, first):
        found = await session.scalar(
            update(Attachment)
            .where(Attachment.id == attachment_id, Attachment.user_id == user.id, is_free)
            .values(message_id=question_id, position=position)
            .returning(Attachment.id)
        )
        if found is None:
            raise AttachmentNotFound


async def list_attachments(
    session: AsyncSession, user: User, question_ids: Sequence[UUID], *more: Any
) -> dict[UUID, list[Row]]:
    """List what was added to each of these questions, in the order of the user.

    more: columns to read besides those that the website needs.
    """
    rows = await session.execute(
        select(*SUMMARY, *more)
        .where(Attachment.user_id == user.id, Attachment.message_id.in_(question_ids))
        .order_by(Attachment.position)
    )
    attachments = defaultdict(list)
    for row in rows:
        attachments[row.message_id].append(row)
    return attachments


async def read_contents(
    session: AsyncSession, user: User, attachment_ids: Sequence[UUID]
) -> dict[UUID, str | bytes]:
    """Read the text or the photo of each of these attachments."""
    rows = await session.execute(
        select(Attachment.id, Attachment.text, Attachment.photo).where(
            Attachment.user_id == user.id, Attachment.id.in_(attachment_ids)
        )
    )
    return {row.id: row.photo if row.text is None else row.text for row in rows}
