# OmniChat

A bring-your-own-key AI workspace. Connect your own API keys from different AI providers, chat with any of their models in one place, ask questions about your own documents, and see what each conversation costs.

> **Status:** early development. Chatting with your own keys works. The planned features will be added step by step.

## What works today

- **One chat for many providers:** paste a key from Claude, OpenAI, Gemini, Groq, Mistral, DeepSeek, Grok or OpenRouter, and pick any of the chat models it unlocks. You can switch models in the middle of a chat, and answers are streamed word by word.
- **Bring your own key:** a key stays in the browser tab and is cleared when the tab is closed. The server passes it on with each message, and never logs or stores it.

## Planned features

- **Accounts:** sign in with Google to keep your chats. Saving a key is optional, and saved keys are encrypted.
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
├── netlify.toml  # How Netlify builds the frontend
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
uv run uvicorn app.main:app --reload --reload-dir app
```

`--reload-dir app` watches only the app's own code for changes. Without it, the server also keeps checking the thousands of library files in `.venv`, which costs a lot of processor time.

The API runs at http://localhost:8000, and the interactive API docs are at http://localhost:8000/docs.

### Run the frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

The app runs at http://localhost:3000.

## Deployment

The two applications are deployed separately.

### Frontend

Connect the repository to a [Netlify](https://www.netlify.com/) project. Every push to `main` then builds and publishes the website. The build settings are in `netlify.toml`, so none have to be entered on Netlify's website.

### Backend

Netlify cannot run a Python server, so the API needs another host. From the `backend` folder, the start command is:

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

### Connect the two

| Variable | Where to set it | Value |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | Netlify | The address of the API, for example `https://api.example.com` |
| `ALLOWED_ORIGINS` | The host of the API | The address of the website, for example `https://omnichat.example.com` |

`NEXT_PUBLIC_API_URL` becomes part of the website when it is built, so publish the website again after changing it. Until it is set, the website opens but tells visitors that it is not connected to a server.
