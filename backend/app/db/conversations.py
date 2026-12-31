"""Reads and writes chats. Every query in here leaves out the chats of other users."""

import re
from collections.abc import Sequence
from itertools import takewhile
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Row, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import Conversation, Message, User
from app.db.session import new_session
from app.schemas.chat import ChatRequest


def is_from(user: User) -> ColumnElement[bool]:
    """The condition that a message is in one of the user's own chats."""
    own_chats = select(Conversation.id).where(Conversation.user_id == user.id)
    return Message.conversation_id.in_(own_chats)


def storable(text: str) -> str:
    """Leave out the character NUL. A copied text can contain it, but PostgreSQL refuses it."""
    return text.replace("\0", "")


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
        )
        .join(answer, answer.answer_to == question.id)
        .join(Conversation, Conversation.id == question.conversation_id)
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
            title=storable(" ".join(request.question.split()[:6])[:80]),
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
                content=storable(request.question),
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


async def save_answer(user: User, answer_id: UUID, text: str, **result: Any) -> None:
    """Fill in an answer when it has ended. If it was deleted by then, nothing happens.

    This opens its own session, because the one of the request may be closed already.
    """
    # Some open models begin with their private thinking. The website does not show it either.
    text = re.sub(r"^\s*<think>.*?(</think>\s*|\Z)", "", text, flags=re.DOTALL)

    async with new_session() as session:
        await session.execute(
            update(Message)
            .where(Message.id == answer_id, is_from(user))
            .values(content=storable(text), **result)
        )
        await session.commit()
