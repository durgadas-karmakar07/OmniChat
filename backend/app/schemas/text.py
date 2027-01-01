"""Texts in requests."""

from typing import Annotated, Any

from pydantic import BeforeValidator, Field

from app.core.text import repair


def _repair(value: Any) -> Any:
    return repair(value) if isinstance(value, str) else value


# Without the repair, half an emoji is refused, and the database refuses the character NUL.
AnyText = Annotated[str, BeforeValidator(_repair)]
Text = Annotated[AnyText, Field(min_length=1)]

# No company has longer names. The database could not even find a limit by a very long one.
Name = Annotated[Text, Field(max_length=300)]
