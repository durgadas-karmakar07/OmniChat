"""Asks a provider about the account of a key. Only two of them tell more than their limits."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from app.llm.base import ProviderError
from app.llm.registry import get_adapter
from app.schemas.usage import Account, Balance, Spent
from app.usage.limits import tidy, to_limit, to_moment
from app.usage.numbers import to_fields, to_list, to_number

AccountProvider = Literal["deepseek", "openrouter"]

# In seconds. The website shows everything else without this, so nobody should wait for long.
LONGEST_WAIT = 10

# The words of OpenRouter for the time after which a spending limit starts again.
PERIODS = {"daily": "day", "weekly": "week", "monthly": "month"}


async def read_account(provider: AccountProvider, api_key: str) -> Account:
    """Ask how much money is left or was spent. The key is only passed on."""
    adapter = await get_adapter(provider)
    try:
        async with asyncio.timeout(LONGEST_WAIT):
            if provider == "deepseek":
                return read_deepseek(await adapter.get("/user/balance", api_key))
            return read_openrouter(await adapter.get("/key", api_key))
    except TimeoutError:
        raise ProviderError("provider_error", "") from None


def read_deepseek(reply: Any) -> Account:
    balances = []
    for entry in map(to_fields, to_list(to_fields(reply).get("balance_infos"))):
        currency, amount = entry.get("currency"), to_number(entry.get("total_balance"))
        if currency in ("CNY", "USD") and amount is not None:
            balances.append(Balance(currency=currency, amount=amount))
    return Account(balances=balances)


def read_openrouter(reply: Any) -> Account:
    key = to_fields(to_fields(reply).get("data"))
    spent = {
        "day": to_number(key.get("usage_daily")),
        "week": to_number(key.get("usage_weekly")),
        "month": to_number(key.get("usage_monthly")),
        "total": to_number(key.get("usage")),
    }
    # Of several budgets, this is the one that stops the key first.
    budget = to_fields(key.get("effective_budget"))
    free = to_fields(key.get("free_model_daily_requests"))
    tomorrow = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow += timedelta(days=1)
    return Account(
        spent=None if None in spent.values() else Spent(**spent),
        limits=tidy(
            [
                to_limit(
                    "usd",
                    PERIODS.get(str(budget.get("reset_interval"))),
                    budget.get("limit_usd"),
                    budget.get("remaining_usd"),
                    to_moment(budget.get("resets_at")),
                ),
                to_limit(
                    "free_requests", "day", free.get("limit"), free.get("remaining"), tomorrow
                ),
            ]
        ),
    )
