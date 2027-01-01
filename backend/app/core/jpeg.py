"""Photos, as the website sends them."""

import base64
from typing import Annotated, Any

from pydantic import BeforeValidator

# The website turns every photo into a JPEG. This is how each of them begins, in a page and as such.
DATA_URL = "data:image/jpeg;base64,"
FIRST_BYTES = b"\xff\xd8\xff"


def _decode(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        photo = base64.b64decode(value.removeprefix(DATA_URL), validate=True)
    except ValueError:
        photo = b""
    if not photo.startswith(FIRST_BYTES):
        raise ValueError("This is not a JPEG.")
    return photo


# Comes as base64, with or without the first part of a data URL.
Jpeg = Annotated[bytes, BeforeValidator(_decode)]


def to_data_url(photo: bytes) -> str:
    """Write a photo in the way in which a page can show it, and most AI companies take it."""
    return DATA_URL + base64.b64encode(photo).decode()
