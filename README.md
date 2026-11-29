# OmniChat

A bring-your-own-key AI workspace. Connect your own API keys for OpenAI, Google Gemini, Anthropic Claude or Groq, chat with any of their models in one place, ask questions about your own documents, and see what each conversation costs.

> **Status:** early development. The features below are planned and will be added step by step.

## Planned features

- **One chat for many providers:** switch between OpenAI, Gemini, Claude and Groq models, with answers streamed word by word.
- **Bring your own key:** provider keys are never logged or stored in plain text. Saving a key is optional, and saved keys are encrypted.
- **Chat with documents:** upload a PDF and get answers grounded in its content, with page references.
- **Usage and cost tracking:** token counts and cost for every message and conversation.
- **Prompt templates:** reusable system prompts for common tasks.

## Tech stack

| Area | Tools |
| --- | --- |
| Backend | Python 3.12, FastAPI, uv |
| Database | PostgreSQL with pgvector, SQLAlchemy 2.0 (async), Alembic |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS, shadcn/ui |
| Authentication | Firebase Authentication |

## Repository structure

```text
OmniChat/
├── backend/      # FastAPI application
├── frontend/     # Next.js application
├── .env.example  # Configuration variable names, without real values
└── README.md
```

## Getting started

### Prerequisites

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 automatically if needed)
- [Node.js](https://nodejs.org/) 20.9 or newer, with npm

### Configuration

Configuration variable names are listed in `.env.example`. Copy it to `.env` and fill in your own values. The `.env` file is ignored by Git and must never be committed.

### Run the backend

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload
```

The API runs at http://localhost:8000, and the interactive API docs are at http://localhost:8000/docs.

### Run the frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

The app runs at http://localhost:3000.
