"""The tables of the database. After a change here, create a migration with Alembic."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, ClassVar

from sqlalchemy import DateTime, ForeignKey, Index, MetaData, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Id = Annotated[uuid.UUID, mapped_column(primary_key=True, default=uuid.uuid4)]
Moment = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now())]


class Base(DeclarativeBase):
    """What all tables have in common."""

    type_annotation_map: ClassVar = {str: Text}
    # Names for keys and indexes, so that a later migration can refer to them.
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
        }
    )


class User(Base):
    """Someone who has signed in. Firebase keeps their password, not this table."""

    __tablename__ = "users"

    id: Mapped[Id]
    # This is what identifies a user. An email address can move to another account.
    firebase_uid: Mapped[str] = mapped_column(unique=True)
    email: Mapped[str | None]
    # Only what the user has chosen in this app. The website knows what the account says.
    name: Mapped[str | None]
    # A JPEG. Every request reads its user, but hardly any needs the photo, so it is left out.
    photo: Mapped[bytes | None] = mapped_column(deferred=True, deferred_raiseload=True)
    created_at: Mapped[Moment]


class PromptTemplate(Base):
    """A system prompt that a user can start chats with."""

    __tablename__ = "prompt_templates"

    id: Mapped[Id]
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str]
    system_prompt: Mapped[str]
    created_at: Mapped[Moment]


class Conversation(Base):
    """One chat."""

    __tablename__ = "conversations"
    # For the list of a user's chats, which starts with the one used last.
    __table_args__ = (Index("ix_conversations_user_id_updated_at", "user_id", "updated_at"),)

    # The browser chooses the id, so it can show a new chat before the server has replied.
    id: Mapped[Id]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str]
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("prompt_templates.id", ondelete="SET NULL")
    )
    updated_at: Mapped[Moment]


class Message(Base):
    """A question from the user, or an answer from a model."""

    __tablename__ = "messages"

    id: Mapped[Id]
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str]  # "user" or "assistant"
    content: Mapped[str]
    created_at: Mapped[Moment]

    # The rest is only filled in for answers. First, the question it belongs to.
    answer_to: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), unique=True
    )
    # Every answer has its own model, because people can switch in the middle of a chat.
    provider: Mapped[str | None]
    model: Mapped[str | None]
    model_name: Mapped[str | None]
    # Set only when a different model than the chosen one wrote the answer.
    answered_by: Mapped[str | None]
    # "writing" until it ends, then "finished", "cut_off", "refused", "stopped" or "failed".
    status: Mapped[str | None]
    # Why it failed, as one of the codes that the website can explain.
    problem: Mapped[str | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]


class Attachment(Base):
    """A photo, a file or a page that a user added to a question."""

    __tablename__ = "attachments"

    id: Mapped[Id]
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # The question it belongs to. Empty until that question is sent.
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )
    # Its place among the attachments of the question, in the order the user chose.
    position: Mapped[int] = mapped_column(server_default="0")
    kind: Mapped[str]  # "photo", "file" or "link"
    name: Mapped[str]
    # Where a page is. Empty for photos and files.
    address: Mapped[str | None]
    # What is in a file or a page. The browser has read it. Empty for photos.
    text: Mapped[str | None]
    # A JPEG. Empty for files and pages.
    photo: Mapped[bytes | None]
    # How many bytes the text or the photo has.
    size: Mapped[int]
    # True if the text was too long, and only the first part of it is here.
    is_cut: Mapped[bool]
    created_at: Mapped[Moment]


class Usage(Base):
    """What one answer used and cost. This stays when the answer or its chat is deleted."""

    __tablename__ = "usage"
    # For adding up what a user spent during some days.
    __table_args__ = (Index("ix_usage_user_id_created_at", "user_id", "created_at"),)

    id: Mapped[Id]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # These two become empty when the chat is deleted, or when the answer is replaced.
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), index=True
    )
    answer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), unique=True
    )
    created_at: Mapped[Moment]
    # The model that wrote the answer, even if the user had chosen a different one.
    provider: Mapped[str]
    model: Mapped[str]
    model_name: Mapped[str]
    input_tokens: Mapped[int]
    # How many of the input tokens came out of the provider's cache, at a lower price.
    cached_tokens: Mapped[int]
    output_tokens: Mapped[int]
    # In US dollars. Empty if nobody knows the price of the model.
    cost_usd: Mapped[Decimal | None]
    # True if the provider did not say how many tokens it counted, so they are our own guess.
    estimated: Mapped[bool]


class Limits(Base):
    """How much of a model a user may still use, as the provider reported it last."""

    __tablename__ = "limits"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(primary_key=True)
    model_name: Mapped[str]
    seen_at: Mapped[Moment]
    # A list of the Limit objects in app/usage/limits.py.
    limits: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
