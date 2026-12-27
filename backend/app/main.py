"""OmniChat API application entry point."""

import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.chat import router as chat_router
from app.api.models import router as models_router
from app.llm.base import ERROR_CODES, ProviderError

app = FastAPI(
    title="OmniChat API",
    version="0.1.0",
    description="Backend for the OmniChat bring-your-own-key AI workspace.",
)

# Browsers block a page from calling another origin unless that origin allows it.
# The frontend runs on port 3000 and this API on port 8000, so they count as two origins.
# A deployed API gets the address of its website from ALLOWED_ORIGINS instead. Several
# addresses are separated by commas.
allowed_origins = os.environ.get("ALLOWED_ORIGINS") or "http://localhost:3000"

app.add_middleware(
    CORSMiddleware,
    # Browsers send an origin without a slash at the end, so one in the setting would never match.
    allow_origins=[origin.strip().rstrip("/") for origin in allowed_origins.split(",")],
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-Provider-Key"],
)

app.include_router(chat_router)
app.include_router(models_router)


@app.exception_handler(ProviderError)
async def provider_error_handler(_request: Request, error: ProviderError) -> JSONResponse:
    """Send a provider's error to the browser in one shape, whoever the provider is."""
    statuses = {code: status for status, code in ERROR_CODES.items()} | {"bad_request": 400}
    return JSONResponse(
        # 502 means that the server behind this one is the one with the problem.
        status_code=statuses.get(error.code, 502),
        content={"detail": {"code": error.code, "message": error.message}},
    )


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    """Show the API docs to someone who opens the address of the API in a browser."""
    return RedirectResponse("/docs")


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    """Report that the API is running."""
    return {"status": "ok"}
