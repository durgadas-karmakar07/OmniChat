"""What the website sends and hears about the user's profile."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

from app.core.jpeg import Jpeg
from app.schemas.text import AnyText


def _tidy(name: str) -> str:
    """Put a name on one line, without spaces around it."""
    name = " ".join(name.split())
    if not any(letter.isprintable() and letter != " " for letter in name):
        raise ValueError("A name needs at least one letter.")
    if len(name) > 80:
        raise ValueError("A name can have up to 80 letters.")
    return name


class Profile(BaseModel):
    """What the user has chosen. None means that the one of their account is shown."""

    name: str | None
    # As a data URL.
    photo: str | None


class ProfileChange(BaseModel):
    """What to change. Something that is missing stays as it is, and None takes it away."""

    name: Annotated[AnyText, AfterValidator(_tidy)] | None = None
    photo: Annotated[Jpeg, Field(max_length=200 * 1024)] | None = None
