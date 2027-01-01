"""Reads what answers used and cost, and keeps the newest limits. All of it is per user."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Row, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, Limits, Usage, User
from app.schemas.chat import ChatRequest
from app.usage.limits import Limit, tidy

COST = func.coalesce(func.sum(Usage.cost_usd), 0)
# These are asked for the whole time, and for every day, model and chat.
TOTALS = (
    func.count().label("answers"),
    func.coalesce(func.sum(Usage.input_tokens), 0).label("input_tokens"),
    func.coalesce(func.sum(Usage.cached_tokens), 0).label("cached_tokens"),
    func.coalesce(func.sum(Usage.output_tokens), 0).label("output_tokens"),
    COST.label("cost_usd"),
    func.count().filter(Usage.estimated).label("estimated_answers"),
    func.count().filter(Usage.cost_usd.is_(None)).label("unpriced_answers"),
)
MOST_EXPENSIVE_FIRST = (
    COST.desc(),
    (func.sum(Usage.input_tokens) + func.sum(Usage.output_tokens)).desc(),
)

# A day at Google begins at midnight in California. PostgreSQL works out when that is, because it
# knows when the clocks change there.
CALIFORNIA = "America/Los_Angeles"
DAY_BEGAN = func.date_trunc("day", func.now(), CALIFORNIA)
DAY_ENDS = func.timezone(CALIFORNIA, func.timezone(CALIFORNIA, DAY_BEGAN) + timedelta(days=1))
MINUTE = timedelta(minutes=1)


async def is_timezone(session: AsyncSession, name: str) -> bool:
    """Ask the database whether it knows a time zone. Python has no list of them on Windows."""
    try:
        await session.execute(select(func.timezone(name, func.now())))
    except DataError:
        return False
    return True


async def add_up_usage(
    session: AsyncSession, user: User, first_day: date, last_day: date, timezone: str
) -> dict[str, Any]:
    """Add up what a user's answers used and cost, from one day to another in a time zone."""
    day = cast(func.timezone(timezone, Usage.created_at), Date)
    chosen = (Usage.user_id == user.id, day.between(first_day, last_day))

    total = await session.execute(select(*TOTALS).where(*chosen))
    days = await session.execute(
        select(day.label("date"), Usage.provider, *TOTALS)
        .where(*chosen)
        .group_by("date", Usage.provider)
        .order_by("date", Usage.provider)
    )
    # After a fallback, the name of a model is its id. A real name is better, if there is one.
    real_name = func.max(Usage.model_name).filter(Usage.model_name != Usage.model)
    models = await session.execute(
        select(
            Usage.provider,
            Usage.model,
            func.coalesce(real_name, Usage.model).label("name"),
            *TOTALS,
        )
        .where(*chosen)
        .group_by(Usage.provider, Usage.model)
        .order_by(*MOST_EXPENSIVE_FIRST, Usage.provider, Usage.model)
    )
    chats = await session.execute(
        select(Conversation.id, Conversation.title, *TOTALS)
        .join(Usage, Usage.conversation_id == Conversation.id)
        .where(*chosen)
        .group_by(Conversation.id)
        .order_by(*MOST_EXPENSIVE_FIRST, Conversation.id)
        .limit(10)
    )
    return {
        "total": total.one(),
        "days": days.all(),
        "models": models.all(),
        "chats": chats.all(),
    }


async def get_limits(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    """Read the newest limits of every model that a user has asked. The latest come first."""
    known = await session.execute(
        select(
            Limits.provider,
            Limits.model,
            Limits.model_name.label("name"),
            Limits.seen_at,
            Limits.limits,
        )
        .where(Limits.user_id == user.id)
        # Those of Gemini are counted right now, so none are newer.
        .order_by((Limits.provider == "gemini").desc(), Limits.seen_at.desc())
    )
    models = [
        await count_gemini(session, user, row) if row.provider == "gemini" else dict(row._mapping)
        for row in known.all()
    ]
    # What Gemini told about a model may not be true any more. Then there is nothing to show.
    return [model for model in models if model["limits"]]


async def count_gemini(session: AsyncSession, user: User, known: Row) -> dict[str, Any]:
    """Work out how much is left of the limits of a Gemini model.

    Gemini tells a limit only in the error that says that it is reached. So what is used of it
    is counted here: the user's answers of this day, or of the last 60 seconds.
    """
    limits = []
    for limit in known.limits:
        if limit["unit"] not in ("requests", "input_tokens") or limit["per"] not in (
            "minute",
            "day",
        ):
            continue  # This cannot be counted here.
        is_per_day = limit["per"] == "day"
        began = DAY_BEGAN if is_per_day else func.now() - MINUTE
        result = await session.execute(
            select(
                began.label("began"),
                DAY_ENDS.label("day_ends"),
                func.count().label("requests"),
                func.coalesce(func.sum(Usage.input_tokens), 0).label("input_tokens"),
                func.max(Usage.created_at).label("last_use"),
            ).where(
                Usage.user_id == user.id,
                Usage.provider == known.provider,
                Usage.model == known.model,
                Usage.created_at >= began,
            )
        )
        period = result.one()
        remaining = limit["limit"] - getattr(period, limit["unit"])
        last_use = period.last_use
        if limit["remaining"] == 0 and known.seen_at >= (last_use or period.began):
            # It was reached in this period, and no answer came after that.
            remaining, last_use = 0, known.seen_at
        elif is_per_day and remaining < 0:
            # Gemini answers more often than that, so the key has a higher limit by now.
            continue
        if is_per_day:
            resets_at = period.day_ends
        else:
            resets_at = last_use + MINUTE if last_use else None
        limits.append(limit | {"remaining": max(remaining, 0), "resets_at": resets_at})
    return {**known._mapping, "seen_at": datetime.now(UTC), "limits": limits}


async def save_limits(
    session: AsyncSession,
    user: User,
    request: ChatRequest,
    limits: Sequence[Limit],
    seen_at: datetime,
) -> None:
    """Remember the limits of a model, unless newer ones are known already.

    That happens when two answers are written at once and the older one ends last.
    """
    if request.provider == "gemini":
        limits = await add_earlier_limits(session, user, request, limits)
    row = insert(Limits).values(
        user_id=user.id,
        provider=request.provider,
        model=request.model,
        model_name=request.model_name,
        seen_at=seen_at,
        limits=[limit.model_dump(mode="json") for limit in limits],
    )
    await session.execute(
        row.on_conflict_do_update(
            index_elements=[Limits.user_id, Limits.provider, Limits.model],
            set_={
                "model_name": row.excluded.model_name,
                "seen_at": row.excluded.seen_at,
                "limits": row.excluded.limits,
            },
            where=Limits.seen_at < row.excluded.seen_at,
        )
    )


async def add_earlier_limits(
    session: AsyncSession, user: User, request: ChatRequest, limits: Sequence[Limit]
) -> list[Limit]:
    """Keep what Gemini told earlier about a model. An error only names the limits it is about."""
    earlier = await session.scalar(
        select(Limits.limits).where(
            Limits.user_id == user.id,
            Limits.provider == request.provider,
            Limits.model == request.model,
        )
    )
    # Something must be left of those that this error does not name.
    return tidy(
        [*limits, *(Limit(**known | {"remaining": known["limit"]}) for known in earlier or [])]
    )
