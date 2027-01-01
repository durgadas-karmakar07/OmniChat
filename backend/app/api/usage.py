"""What the answers cost, how much may still be used, and what that is in other currencies."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Query

from app.core.auth import CurrentUser
from app.db.session import SessionDep
from app.db.usage import add_up_usage, get_limits, is_timezone
from app.schemas.usage import Account, ModelLimits, Rates, UsageSummary
from app.usage.account import AccountProvider, read_account
from app.usage.prices import price_list
from app.usage.rates import get_rates

router = APIRouter(prefix="/api", tags=["usage"])


@router.get("/usage/summary", response_model=UsageSummary)
async def read_summary(
    user: CurrentUser,
    session: SessionDep,
    first_day: Annotated[date, Query(alias="from")],
    last_day: Annotated[date, Query(alias="to")],
    timezone: Annotated[str, Query(examples=["Asia/Kolkata"])],
) -> dict[str, Any]:
    """Add up what the user's answers used and cost. Both days count as well."""
    if first_day > last_day:
        raise HTTPException(
            422, {"code": "bad_request", "message": "The first day is after the last one."}
        )
    if not await is_timezone(session, timezone):
        raise HTTPException(422, {"code": "bad_request", "message": "This time zone is unknown."})
    summary = await add_up_usage(session, user, first_day, last_day, timezone)
    return summary | {"prices_date": price_list["date"]}


@router.get("/usage/limits", response_model=list[ModelLimits])
async def list_limits(user: CurrentUser, session: SessionDep) -> list[dict[str, Any]]:
    """List how much of each model the user may still use. The latest numbers come first."""
    return await get_limits(session, user)


@router.get("/usage/account")
async def show_account(
    provider: AccountProvider,
    x_provider_key: Annotated[str, Header(min_length=1)],
) -> Account:
    """Ask a provider how much money is left. The key is passed on and not kept."""
    return await read_account(provider, x_provider_key)


@router.get("/rates")
async def show_rates() -> Rates:
    """Show what one US dollar is worth in every currency."""
    return await get_rates()
