"""OmniChat API application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router

app = FastAPI(
    title="OmniChat API",
    version="0.1.0",
    description="Backend for the OmniChat bring-your-own-key AI workspace.",
)

# Browsers block a page from calling another origin unless that origin allows it.
# The frontend runs on port 3000 and this API on port 8000, so they count as two origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-Provider-Key"],
)

app.include_router(chat_router)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    """Report that the API is running."""
    return {"status": "ok"}
