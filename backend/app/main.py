"""OmniChat API application entry point."""

from fastapi import FastAPI

app = FastAPI(
    title="OmniChat API",
    version="0.1.0",
    description="Backend for the OmniChat bring-your-own-key AI workspace.",
)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    """Report that the API is running."""
    return {"status": "ok"}
