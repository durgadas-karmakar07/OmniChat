"""The saved chats of a user."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import Row, delete, func, or_, select

from app.core.auth import CurrentUser
from app.db.attachments import list_attachments
from app.db.conversations import get_turns
from app.db.models import Conversation, Usage
from app.db.session import SessionDep
from app.schemas.conversations import ConversationSummary, Turn

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


def chat_not_found() -> HTTPException:
    """The same reply for a missing chat and for someone else's, so it gives nothing away."""
    return HTTPException(404, {"code": "chat_not_found", "message": "You have no such chat."})


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(user: CurrentUser, session: SessionDep) -> Sequence[Row]:
    """List the user's chats with what they cost. The one that was used last comes first."""
    is_uncertain = func.bool_or(or_(Usage.estimated, Usage.cost_usd.is_(None)))
    chats = await session.execute(
        select(
            Conversation.id,
            Conversation.title,
            func.sum(Usage.cost_usd).label("cost_usd"),
            # A chat in which no answer was counted yet is not uncertain, but simply empty.
            func.coalesce(is_uncertain.filter(Usage.id.is_not(None)), False).label("estimated"),
        )
        .outerjoin(Usage, Usage.conversation_id == Conversation.id)
        .where(Conversation.user_id == user.id)
        .group_by(Conversation.id)
        .order_by(Conversation.updated_at.desc())
    )
    return chats.all()


@router.get("/{conversation_id}", response_model=list[Turn])
async def read_conversation(
    conversation_id: UUID, user: CurrentUser, session: SessionDep
) -> list[dict[str, Any]]:
    """Read the questions and answers of one chat, oldest first."""
    turns = await get_turns(session, user, conversation_id)
    if not turns:
        raise chat_not_found()
    attachments = await list_attachments(session, user, [turn.id for turn in turns])
    return [
        {**turn._mapping, "attachments": [row._mapping for row in attachments.get(turn.id, [])]}
        for turn in turns
    ]


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID, user: CurrentUser, session: SessionDep
) -> None:
    """Delete a chat for good. The database deletes its messages along with it."""
    deleted = await session.scalar(
        delete(Conversation)
        .where(Conversation.id == conversation_id, Conversation.user_id == user.id)
        .returning(Conversation.id)
    )
    await session.commit()
    if deleted is None:
        raise chat_not_found()
