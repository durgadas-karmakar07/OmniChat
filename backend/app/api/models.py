"""Lists the models that a key can use."""

from typing import Annotated

from fastapi import APIRouter, Header

from app.llm.base import Model
from app.llm.registry import ProviderId, get_adapter

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("")
async def list_models(
    provider: ProviderId,
    x_provider_key: Annotated[str, Header(min_length=1)],
) -> list[Model]:
    """List the chat models of one provider. A wrong key gives an error instead."""
    adapter = await get_adapter(provider)
    return await adapter.list_models(x_provider_key)
