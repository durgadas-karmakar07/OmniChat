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

The two applications are deployed separately: the website on [Netlify](https://www.netlify.com/) and the API on [Vercel](https://vercel.com/). Both have a free plan. Once they are set up, they update themselves when you push to `main`.

### Frontend

Import the repository into a Netlify project. There is nothing to fill in, because the settings are in `netlify.toml`. Netlify builds a new version whenever `frontend/` or `netlify.toml` changes. Its Free plan covers about 20 new versions a month, and pauses the website when they are used up.

The build turns the website into plain files, so another host for static websites works too, if it is set up with the same headers and the same `NEXT_PUBLIC_API_URL`.

### Backend

Import the same repository into a Vercel project:

1. Set **Root Directory** to `backend`. Vercel then recognizes the FastAPI application.
2. Add the environment variable `ALLOWED_ORIGINS`. Its value is the address of the website, for example `https://omnichat.example.com`.
3. Deploy. The address of the API is then listed under **Settings > Domains**, in the form `https://<project>.vercel.app`. Opening it shows the API docs. Don't use the longer address of a single deployment, because it asks visitors to log in to Vercel.

`backend/vercel.json` runs the API in Mumbai. Change the [region](https://vercel.com/docs/regions) to one near your users.

On Vercel, an answer can take five minutes at most. Vercel also doesn't tell a Python server when a visitor presses **Stop**, so the provider still finishes that answer and charges for it. A host that runs the API as an ordinary server has neither limit. The start command there is:

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

### Connect the two

In `netlify.toml`, set `NEXT_PUBLIC_API_URL` to the address of the API, and add the same address to `connect-src`. Until then, the website opens but tells visitors that it is not connected to a server.

Copy the address from Vercel instead of typing it, because visitors' keys are sent there. For the same reason, take it out of `netlify.toml` before you delete or rename the Vercel project: someone else could then get that address.
