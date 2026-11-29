"""OmniChat API application entry point."""

from fastapi import FastAPI

from app.api.chat import router as chat_router

app = FastAPI(
    title="OmniChat API",
    version="0.1.0",
    description="Backend for the OmniChat bring-your-own-key AI workspace.",
)

app.include_router(chat_router)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    """Report that the API is running."""
    return {"status": "ok"}
