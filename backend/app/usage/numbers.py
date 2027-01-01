"""Reads the values that companies send along with their answers.

A strange value must never break an answer: the answer matters, the number only informs. So
everything in here returns nothing for what makes no sense, and never fails.
"""

from decimal import Decimal
from typing import Any

# A larger number is a mistake. A browser could not even count that far exactly.
LARGEST = 10**15
# No answer needs this many, and a column in the database has room for them.
MOST_TOKENS = 100_000_000


def to_fields(value: Any) -> dict[str, Any]:
    """Return what is in an object, with the fields that an SDK got but does not know."""
    if hasattr(value, "to_dict"):
        value = value.to_dict(warnings=False)
    return value if isinstance(value, dict) else {}


def to_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def to_number(value: Any) -> int | float | None:
    """Read a number, which some companies write as text."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    # The comparison is false for NaN as well, which stands for "not a number".
    if isinstance(value, bool) or not -LARGEST <= number <= LARGEST:
        return None
    return int(number) if number.is_integer() else number


def to_tokens(value: Any) -> int | None:
    number = to_number(value)
    return number if isinstance(number, int) and 0 <= number <= MOST_TOKENS else None


def to_money(value: Any) -> Decimal | None:
    """Read an amount of money. Decimals are exact. With floats, 0.1 + 0.2 is not quite 0.3."""
    number = to_number(value)
    return None if number is None or number < 0 else Decimal(str(number))
