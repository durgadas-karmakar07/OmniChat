"""Reads and writes chats. Every query in here leaves out the chats of other users."""

import logging
import re
from collections.abc import Sequence
from datetime import datetime
from itertools import takewhile
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Row, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.text import repair
from app.db import attachments
from app.db.attachments import attach, count_storage
from app.db.models import Attachment, Conversation, Message, Usage, User
from app.db.session import new_session
from app.db.usage import save_limits
from app.schemas.chat import ChatRequest
from app.usage.limits import Limit

logger = logging.getLogger(__name__)

# In bytes, for the questions and answers of one chat. All of them are sent with every question.
MOST_IN_CHAT = 4 * 1024 * 1024


def is_from(user: User) -> ColumnElement[bool]:
    """The condition that a message is in one of the user's own chats."""
    own_chats = select(Conversation.id).where(Conversation.user_id == user.id)
    return Message.conversation_id.in_(own_chats)


class EmptyQuestion(Exception):
    """There is neither a question nor anything that was added to it."""


class ChatChanged(Exception):
    """Changing this question would delete newer ones that the user has not seen yet."""


class ChatFull(Exception):
    """There is so much in this chat that one more question would be too much for the server."""


class StorageFull(Exception):
    """The user has no room left for this question."""


def to_title(text: str) -> str:
    return " ".join(text.split()[:6])[:80]


async def get_turns(session: AsyncSession, user: User, conversation_id: UUID) -> Sequence[Row]:
    """Read the questions of a chat together with their answers, oldest first.

    Every chat has at least one. An empty list means that this user has no such chat.
    """
    question, answer = aliased(Message), aliased(Message)
    turns = await session.execute(
        select(
            question.id,
            question.content.label("question"),
            answer.content.label("answer"),
            answer.provider,
            answer.model,
            answer.model_name,
            answer.answered_by,
            answer.status,
            answer.problem,
            answer.input_tokens,
            answer.output_tokens,
            Usage.cost_usd,
            func.coalesce(Usage.estimated, False).label("estimated"),
        )
        .join(answer, answer.answer_to == question.id)
        .join(Conversation, Conversation.id == question.conversation_id)
        # A question that was refused has no usage. Neither has an answer from long ago.
        .outerjoin(Usage, Usage.answer_id == answer.id)
        .where(Conversation.id == conversation_id, Conversation.user_id == user.id)
        .order_by(question.created_at)
    )
    return turns.all()


async def count_earlier(
    session: AsyncSession, user: User, conversation_id: UUID, question_id: UUID
) -> int:
    """Add up how many bytes were said in a chat before this question. For a new one that is all."""
    question, answer, this = aliased(Message), aliased(Message), aliased(Message)
    asked_at = (
        select(this.created_at)
        .where(this.id == question_id, this.conversation_id == conversation_id)
        .scalar_subquery()
    )
    size = func.octet_length(question.content) + func.octet_length(answer.content)
    return await session.scalar(
        select(func.coalesce(func.sum(size), 0))
        .join(answer, answer.answer_to == question.id)
        .join(Conversation, Conversation.id == question.conversation_id)
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
            # An answer can be newer than the next question, so only the questions are compared.
            or_(asked_at.is_(None), question.created_at < asked_at),
        )
    )


async def save_question(
    session: AsyncSession, user: User, request: ChatRequest
) -> tuple[UUID, str, Sequence[Row]] | None:
    """Save a question together with an empty answer, which `save_answer` fills in later.

    Returns the id of that answer, the question as it is saved, and what was said in the chat
    before it. Returns None if the chat belongs to someone else, or the question to another chat.
    Raises AttachmentNotFound, EmptyQuestion, ChatChanged, ChatFull or StorageFull. Nothing is
    saved in these cases.
    """
    question = request.question
    used_before = await count_storage(session, user)
    chat_id = await session.scalar(
        # Start the chat, or mark it as used just now if this user already has it.
        insert(Conversation)
        .values(
            id=request.conversation_id,
            user_id=user.id,
            title=to_title(request.question),
        )
        .on_conflict_do_update(
            index_elements=[Conversation.id],
            set_={"updated_at": func.now()},
            where=Conversation.user_id == user.id,
        )
        .returning(Conversation.id)
    )
    if chat_id is None:
        return None

    # This comes before the chat is loaded, which takes a lot of memory if it is that long. Trying
    # again and changing an early question stay possible in a full chat.
    if await count_earlier(session, user, chat_id, request.question_id) > MOST_IN_CHAT:
        raise ChatFull

    turns = await get_turns(session, user, chat_id)
    earlier = list(takewhile(lambda turn: turn.id != request.question_id, turns))
    is_known = len(earlier) < len(turns)
    if is_known:
        # The user pressed "Try again" or changed the question. The old answer makes room for the
        # new one.
        await session.execute(
            delete(Message).where(Message.answer_to == request.question_id, is_from(user))
        )
        if request.is_edit:
            # What came later belonged to the old question. The database deletes the answers and
            # attachments along with their questions.
            later = {turn.id for turn in turns[len(earlier) + 1 :]}
            if not later.issubset(request.later_question_ids):
                raise ChatChanged
            await session.execute(delete(Message).where(Message.id.in_(later), is_from(user)))
            await session.execute(
                update(Message)
                .where(Message.id == request.question_id, is_from(user))
                .values(content=question)
            )
        else:
            # It can have been changed in another tab, which this one has not heard of.
            question = turns[len(earlier)].question
    else:
        session.add(
            Message(
                id=request.question_id,
                conversation_id=chat_id,
                role="user",
                content=question,
            )
        )
        try:
            await session.flush()
        except IntegrityError:
            return None

    await attach(session, user, request.question_id, request.attachment_ids)
    if not question.strip():
        title = await first_attachment_name(session, user, request.question_id)
        if title is None:
            raise EmptyQuestion
    else:
        title = question
    if not earlier and (request.is_edit or not is_known):
        # The first question gives the chat its name.
        await session.execute(
            update(Conversation)
            .where(Conversation.id == chat_id, Conversation.user_id == user.id)
            .values(title=to_title(title))
        )

    answer = Message(
        conversation_id=chat_id,
        role="assistant",
        content="",
        answer_to=request.question_id,
        provider=request.provider,
        model=request.model,
        model_name=request.model_name,
        status="writing",
    )
    session.add(answer)
    # Trying again is always possible, and so is a change that makes room.
    used = await count_storage(session, user)
    if used > attachments.MOST_STORAGE and used > used_before:
        raise StorageFull
    await session.commit()
    return answer.id, question, earlier


async def first_attachment_name(session: AsyncSession, user: User, question_id: UUID) -> str | None:
    return await session.scalar(
        select(Attachment.name)
        .where(Attachment.message_id == question_id, Attachment.user_id == user.id)
        .order_by(Attachment.position)
        .limit(1)
    )


async def save_answer(
    user: User,
    request: ChatRequest,
    answer_id: UUID,
    text: str,
    usage: dict[str, Any] | None,
    limits: Sequence[Limit],
    seen_at: datetime,
    **result: Any,
) -> None:
    """Fill in an answer when it has ended, and note what it used and cost.

    If the answer was deleted by then, it still cost something, so that is noted anyway. This
    opens its own session, because the one of the request may be closed already.
    """
    # Some open models begin with their private thinking. The website does not show it either.
    text = re.sub(r"^\s*<think>.*?(</think>\s*|\Z)", "", text, flags=re.DOTALL)
    if usage:
        result |= {name: usage[name] for name in ("input_tokens", "output_tokens")}

    async with new_session() as session:
        # From here on, the chat cannot be deleted until everything is saved. Whoever deletes it
        # locks the chat first as well, so the two never wait for each other forever.
        chat_id = await session.scalar(
            select(Conversation.id)
            .where(Conversation.id == request.conversation_id, Conversation.user_id == user.id)
            .with_for_update(read=True, key_share=True)
        )
        saved_id = await session.scalar(
            update(Message)
            .where(Message.id == answer_id, is_from(user))
            .values(content=repair(text), **result)
            .returning(Message.id)
        )
        if usage:
            # Another model than the chosen one is only known by its id.
            answered_by = result.get("answered_by")
            session.add(
                Usage(
                    user_id=user.id,
                    conversation_id=chat_id,
                    answer_id=saved_id,
                    provider=request.provider,
                    model=answered_by or request.model,
                    model_name=answered_by or request.model_name,
                    **usage,
                )
            )
        if limits:
            try:
                # If this fails, only this is undone. The answer matters more.
                async with session.begin_nested():
                    await save_limits(session, user, request, limits, seen_at)
            except SQLAlchemyError as error:
                # The text of the error can quote what a user sent, so only its kind is logged.
                kind = type(error).__name__
                logger.warning("Limits of %s were not saved: %s", request.provider, kind)
        await session.commit()
