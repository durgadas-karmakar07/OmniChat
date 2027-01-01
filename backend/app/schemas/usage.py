"""What the API tells about usage, costs and limits. All costs are in US dollars."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from app.usage.limits import Limit


class Totals(BaseModel):
    """What some answers used and cost together."""

    answers: int
    input_tokens: int
    # The part of the input that came out of a provider's cache, at a lower price.
    cached_tokens: int
    output_tokens: int
    cost_usd: float
    # For so many answers, the provider did not count the tokens. Theirs are a guess.
    estimated_answers: int
    # The cost of so many answers is not known, and so not part of the sum.
    unpriced_answers: int


class DayUsage(Totals):
    """The answers of one provider on one day."""

    date: date
    provider: str


class ModelUsage(Totals):
    provider: str
    model: str
    name: str


class ChatUsage(Totals):
    id: UUID
    title: str


class UsageSummary(BaseModel):
    """What the answers during some days used and cost."""

    total: Totals
    days: list[DayUsage]
    models: list[ModelUsage]
    chats: list[ChatUsage]
    # How old the prices are that new answers are counted with.
    prices_date: date


class ModelLimits(BaseModel):
    """How much of a model may still be used. Except for Gemini, the provider reported it."""

    provider: str
    model: str
    name: str
    seen_at: datetime
    limits: list[Limit]


class Balance(BaseModel):
    """Money that was paid to a provider in advance and is not used up yet."""

    currency: str
    amount: float


class Spent(BaseModel):
    """What was spent with a key so far today, this week, this month and ever."""

    day: float
    week: float
    month: float
    total: float


class Account(BaseModel):
    """What a provider tells the owner of a key. It leaves out what the provider does not say."""

    balances: list[Balance] = []
    spent: Spent | None = None
    limits: list[Limit] = []


class Rates(BaseModel):
    """What one US dollar was worth in every currency on a certain day."""

    date: date
    per_usd: dict[str, float]
