"""Reads and writes chats. Every query in here leaves out the chats of other users."""

import logging
import re
from collections.abc import Sequence
from datetime import datetime
from itertools import takewhile
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Row, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.text import repair
from app.db.models import Conversation, Message, Usage, User
from app.db.session import new_session
from app.db.usage import save_limits
from app.schemas.chat import ChatRequest
from app.usage.limits import Limit

logger = logging.getLogger(__name__)


def is_from(user: User) -> ColumnElement[bool]:
    """The condition that a message is in one of the user's own chats."""
    own_chats = select(Conversation.id).where(Conversation.user_id == user.id)
    return Message.conversation_id.in_(own_chats)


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


async def save_question(
    session: AsyncSession, user: User, request: ChatRequest
) -> tuple[UUID, Sequence[Row]] | None:
    """Save a question together with an empty answer, which `save_answer` fills in later.

    Returns the id of that answer and what was said in the chat before this question.
    Returns None if the chat belongs to someone else.
    """
    chat_id = await session.scalar(
        # Start the chat, or mark it as used just now if this user already has it.
        insert(Conversation)
        .values(
            id=request.conversation_id,
            user_id=user.id,
            title=" ".join(request.question.split()[:6])[:80],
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

    turns = await get_turns(session, user, chat_id)
    earlier = list(takewhile(lambda turn: turn.id != request.question_id, turns))
    if len(earlier) < len(turns):
        # The user pressed "Try again". The old answer makes room for the new one.
        await session.execute(
            delete(Message).where(Message.answer_to == request.question_id, is_from(user))
        )
    else:
        session.add(
            Message(
                id=request.question_id,
                conversation_id=chat_id,
                role="user",
                content=request.question,
            )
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
    await session.commit()
    return answer.id, earlier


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
