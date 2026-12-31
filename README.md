# OmniChat

A bring-your-own-key AI workspace. Connect your own API keys from different AI providers, chat with any of their models in one place, ask questions about your own documents, and see what each conversation costs.

> **Status:** early development. Signing in, chatting with your own keys and saved chats work. The planned features will be added step by step.

## What works today

- **Accounts and saved chats:** sign in with Google, or with an email address and a password. Your chats are saved, so you find them again on any device. Deleting a chat removes it for good.
- **One chat for many providers:** paste a key from Claude, OpenAI, Gemini, Groq, Mistral, DeepSeek, Grok or OpenRouter, and pick any of the chat models it unlocks. You can switch models in the middle of a chat, and answers are streamed word by word.
- **Bring your own key:** a key stays in the browser tab and is cleared when the tab is closed. The server passes it on with each message, and never logs or stores it.
- **The Earth as it is right now:** a globe made from NASA's pictures turns slowly behind the start page, with the real day and night of this moment. It begins at the home of the company whose model answers next.

## Planned features

- **Saved keys:** save a key, if you want to, so that you don't have to paste it again. Saved keys are encrypted.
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
- A [PostgreSQL](https://www.postgresql.org/) database, on your computer or hosted. [Neon](https://neon.com/) has a free plan.

### Configuration

Configuration variable names are listed in `.env.example`. Copy it to `.env` and fill in your own values. Only `DATABASE_URL` is required. The `.env` file is ignored by Git and must never be committed.

The API creates its tables by itself when it starts, and changes them when a new version needs it.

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

### Run the checks

```bash
cd backend
uv run ruff check .
uv run pytest
```

The backend tests need a running database, but never touch your chats: on the server from `DATABASE_URL`, they use a second database with `_test` at the end of its name. Every run deletes that one and creates it again.

```bash
cd frontend
npm run lint
npx tsc --noEmit
```

### Use your own Firebase project

People sign in with [Firebase Authentication](https://firebase.google.com/docs/auth). This repository is set up for one Firebase project, which only accepts its own website and `localhost`. For your own copy:

1. In the [Firebase console](https://console.firebase.google.com/), create a project and add a web app to it. Copy the values it shows to `frontend/src/lib/auth.ts`. They are not secret.
2. Under **Authentication > Sign-in method**, turn on **Google** and **Email/Password**.
3. Under **Authentication > Settings > Authorized domains**, add `localhost` and the address of your website.
4. Set `FIREBASE_PROJECT_ID` for the API, and put your project's `authDomain` after `frame-src` in `netlify.toml`.

## Deployment

The two applications are deployed separately: the website on [Netlify](https://www.netlify.com/) and the API on [Render](https://render.com/). Both have a free plan.

### Frontend

Import the repository into a Netlify project. There is nothing to fill in, because the settings are in `netlify.toml`. Netlify builds a new version whenever `frontend/` or `netlify.toml` changes. Its Free plan covers about 20 new versions a month, and pauses the website when they are used up.

The build turns the website into plain files, so another host for static websites works too, if it is set up with the same headers and the same `NEXT_PUBLIC_API_URL`.

### Backend

Create a web service on Render from the same repository, in the region nearest to your users:

| Setting | Value |
| --- | --- |
| Root Directory | `backend` |
| Build Command | `uv sync --locked --no-dev` |
| Start Command | `uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/health` |
| Environment variable `ALLOWED_ORIGINS` | The address of the website, for example `https://omnichat.example.com` |
| Environment variable `DATABASE_URL` | The address of the database, with its password. In Neon it is called the connection string. Without it, the API doesn't start. |

Create the database in the same region as the API. Every request asks it something, so a long way between the two makes the whole app slow.

If you choose the repository from your own GitHub account, Render deploys each push to `main` that changes the backend. A service made from a public repository address doesn't notice a push. There, press **Manual Deploy > Deploy latest commit** after each change.

The address of the API is then shown on the page of the service, in the form `https://<service>.onrender.com`. Opening it shows the API docs.

On the [free plan](https://render.com/docs/free), the API goes to sleep after 15 minutes without a visitor and needs a minute or two to start again. The website wakes it as soon as someone opens the page, and tells people what they are waiting for.

[Vercel](https://vercel.com/) may be able to run the API too, with the settings in `backend/vercel.json`, but saving chats has not been tried there. An answer can take five minutes at most. Vercel also doesn't tell a Python server when a visitor presses **Stop**, so the provider still finishes that answer and charges for it.

### Connect the two

In `netlify.toml`, both `NEXT_PUBLIC_API_URL` and `connect-src` contain the address of the API. If you deploy your own copy, change it in both places. Without an address, the website opens but tells visitors that it is not connected to a server.

Copy the address from Render instead of typing it, because visitors' keys are sent there. For the same reason, take it out of `netlify.toml` before you delete the service: someone else could then get that address.

## Credits

The pictures of the Earth are from [NASA Earth Observatory](https://science.nasa.gov/earth/earth-observatory/): the day side is [Blue Marble: Next Generation](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/) of August 2004, and the night side is [Black Marble](https://science.nasa.gov/earth/earth-observatory/earth-at-night/maps/) of 2016. The clouds were drawn by a program, so they don't show the real weather.
