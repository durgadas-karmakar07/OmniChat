"""Knows which models can look at photos.

Some companies say it in their list of models, and that counts. For the others there is the same
list that the prices come from. It can also happen that nobody knows.
"""

import re
from collections.abc import Sequence
from dataclasses import replace

from app.llm.base import Model, ProviderError
from app.usage.prices import find_sight

# What the companies have said since this server started. It is the same for every user.
heard: dict[tuple[str, str], bool] = {}


def add_sight(provider: str, models: Sequence[Model]) -> list[Model]:
    """Fill in what a company did not say about its models, and remember what it did say."""
    heard.update(
        {
            (provider, model.id): model.sees_photos
            for model in models
            if model.sees_photos is not None
        }
    )
    return [replace(model, sees_photos=sees_photos(provider, model.id)) for model in models]


def sees_photos(provider: str, model: str) -> bool | None:
    known = heard.get((provider, model))
    return find_sight(provider, model) if known is None else known


def blames_photos(error: ProviderError) -> bool:
    """Tell whether a model was asked about a photo and its company says that it takes none.

    This is for models that nobody knows anything about. OpenRouter for example answers "No
    endpoints found that support image input", and others that the content has to be a text.
    """
    if error.code not in ("bad_request", "model_not_found"):
        return False
    is_about_size = re.search(
        r"large|size|limit|many|most|maximum|exceed", error.message, re.IGNORECASE
    )
    # "Could not process image" is about a broken photo, but "This model can't process images" and
    # "Invalid content type. image_url is only supported by certain models" are not.
    is_broken = re.search(
        r"process|valid|corrupt|decod|base64", error.message, re.IGNORECASE
    ) and not re.search(r"model", error.message, re.IGNORECASE)
    return not (is_about_size or is_broken) and bool(
        re.search(r"image|photo|vision|multimodal|must be a string", error.message, re.IGNORECASE)
    )
