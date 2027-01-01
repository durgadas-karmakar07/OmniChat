"""OmniChat API application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.attachments import router as attachments_router
from app.api.chat import router as chat_router
from app.api.conversations import router as conversations_router
from app.api.links import router as links_router
from app.api.models import router as models_router
from app.api.profile import router as profile_router
from app.api.usage import router as usage_router
from app.core.auth import get_current_user
from app.core.body import BodyLimit
from app.core.config import settings
from app.db.session import engine, update_tables
from app.llm.base import ERROR_CODES, ProviderError


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Bring the tables up to date before the first request, and disconnect after the last."""
    # In a thread, because Alembic starts an event loop of its own.
    await run_in_threadpool(update_tables)
    yield
    await engine.dispose()


app = FastAPI(
    title="OmniChat API",
    version="0.1.0",
    description="Backend for the OmniChat bring-your-own-key AI workspace.",
    lifespan=lifespan,
)

# This comes first, so that the next one adds its headers to the reply about a large request too.
app.add_middleware(BodyLimit)

# Browsers block a page from calling another origin unless that origin allows it.
# The frontend runs on port 3000 and this API on port 8000, so they count as two origins.
# A deployed API gets the address of its website from ALLOWED_ORIGINS instead.
app.add_middleware(
    CORSMiddleware,
    # Browsers send an origin without a slash at the end, so one in the setting would never match.
    allow_origins=[origin.strip().rstrip("/") for origin in settings.allowed_origins.split(",")],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Provider-Key"],
    # What the website may read besides the reply itself.
    expose_headers=["X-Page-Address", "X-Page-Type"],
)

# Everything under /api is only for people who have signed in.
for router in (
    attachments_router,
    chat_router,
    conversations_router,
    links_router,
    models_router,
    profile_router,
    usage_router,
):
    app.include_router(router, dependencies=[Depends(get_current_user)])


@app.exception_handler(ProviderError)
async def provider_error_handler(_request: Request, error: ProviderError) -> JSONResponse:
    """Send a provider's error to the browser in one shape, whoever the provider is."""
    statuses = {code: status for status, code in ERROR_CODES.items()}
    statuses |= {"bad_request": 400, "no_photos": 400}
    return JSONResponse(
        # 502 means that the server behind this one is the one with the problem.
        status_code=statuses.get(error.code, 502),
        content={"detail": {"code": error.code, "message": error.message}},
    )


@app.exception_handler(RequestValidationError)
async def bad_request_handler(_request: Request, error: RequestValidationError) -> JSONResponse:
    """Say what is wrong with a request, without repeating the photo or the text that it holds."""
    problem = error.errors()[0]
    place = ".".join(map(str, problem["loc"]))
    message = f"{place}: {problem['msg']}"
    return JSONResponse(
        status_code=422, content={"detail": {"code": "bad_request", "message": message}}
    )


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    """Show the API docs to someone who opens the address of the API in a browser."""
    return RedirectResponse("/docs")


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    """Report that the API is running."""
    return {"status": "ok"}
