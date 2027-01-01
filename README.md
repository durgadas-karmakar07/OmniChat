# OmniChat

A bring-your-own-key AI workspace. Connect your own API keys from different AI providers, chat with any of their models in one place, ask questions about your own documents, and see what each conversation costs.

> **Status:** early development. Signing in, chatting with your own keys, adding photos, files and links to a question, saved chats, your profile, and the overview of your usage, limits and costs work. The planned features will be added step by step.

![The start page in dark mode. The Earth hangs in space with the lights of its cities, stars around it, and a message box below it asks for the first question.](docs/images/start-dark.webp)

## What works today

- **Accounts and saved chats:** sign in with Google, or with an email address and a password. Your chats are saved, so you find them again on any device. Deleting a chat removes it for good.
- **One chat for many providers:** paste a key from Claude, OpenAI, Gemini, Groq, Mistral, DeepSeek, Grok or OpenRouter, and pick any of the chat models it unlocks. You can switch models in the middle of a chat, and answers are streamed word by word.
- **Photos, files and links:** add them to a question, and the model can use what they show or say. That works with PDF, Word, Excel and PowerPoint files, every kind of text file, and the address of a web page. Your browser reads the files itself, so only their text is sent, never the file. [More about this](#photos-files-and-links).
- **Copy and edit:** every question can be copied or changed after it was sent. A changed question gets a new answer, from another model if you like.
- **Bring your own key:** a key stays in the browser tab and is cleared when the tab is closed. The server passes it on with each message, and never logs or stores it.
- **Usage, limits and costs:** see what every answer, chat, model and company cost, in Indian rupees, US dollars or any of about 150 other currencies. Bars show how much of a company's limits is used and when they start again. [More about how this is counted](#usage-limits-and-costs).
- **Your profile:** choose your name, your photo, and day, night or the setting of your device. Until you do, the name and the photo come from your Google account, or the name from your email address.
- **The Earth as it is right now:** a globe made from NASA's pictures turns slowly behind the start page, with the real day and night of this moment. It begins at the home of the company whose model answers next. The stars around it wander and blink, each in its own way.

## Screenshots

The people, chats, keys and amounts in these pictures are made up.

| A chat, with what each answer cost | Usage: what you spent, and where |
| --- | --- |
| ![A chat. The answer has a table and a program in Python, and the line below it says how many tokens it used and what they cost.](docs/images/chat-dark.webp) | ![The usage page. A large amount in Indian rupees, the spending of each day as a chart, and the companies with their models.](docs/images/usage-dark.webp) |
| **Adding photos, files and links** | **A question with all three, and its answer** |
| ![The message box on the start page. A menu above its Add button offers Photo, File and Link.](docs/images/add-dark.webp) | ![A sent question with the photo, the file and the page that belong to it, buttons for copying and editing below it, and the answer.](docs/images/question-dark.webp) |
| **Changing a question after it was sent** | **Your profile** |
| ![The question as a text field, with buttons for cancelling and for sending it again.](docs/images/edit-dark.webp) | ![A window with a round photo, a field for the name, the choice between day, night and the system, and a button for signing out.](docs/images/profile-dark.webp) |
| **Limits: how much is used, and when they reset** | **Choosing a model** |
| ![The usage page further down. Bars show how much of each limit is used, and when it starts again.](docs/images/limits-dark.webp) | ![A window with a search box and the models of all connected companies.](docs/images/models-dark.webp) |
| **Adding a key** | **The hidden sidebar with your chats** |
| ![A window with the names of eight companies and a field for the key.](docs/images/key-dark.webp) | ![The sidebar with saved chats, connected keys and the account.](docs/images/sidebar-dark.webp) |
| **Signing in** | **Light mode** |
| ![The sign-in page with a button for Google and fields for an email address and a password.](docs/images/signin-dark.webp) | ![The start page in light mode, with a pale sky around the Earth.](docs/images/start-light.webp) |

On a phone:

![Four screens of a phone next to each other: the start page, a chat, the usage page, and the limits of a company.](docs/images/phone.webp)

## Planned features

- **Saved keys:** save a key, if you want to, so that you don't have to paste it again. Saved keys are encrypted.
- **A library of documents:** save documents once, ask about all of them, and get answers from the right places, with page references.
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
├── docs/images/  # The pictures in this file
├── frontend/     # Next.js application
├── netlify.toml  # How Netlify builds the frontend
├── .env.example  # Configuration variable names, without real values
└── README.md
```

## Getting started

### Prerequisites

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 automatically if needed)
- [Node.js](https://nodejs.org/) 22.13 or newer, with npm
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

## Photos, files and links

Press **Add** in the message box, paste a picture, or drop files on the page. A question can have up to 10 of them.

| What you add | What the model gets |
| --- | --- |
| Photos | The photo, which your browser makes smaller first: at most 1,568 pixels on its longer side. The place where it was taken is removed. Not every model can see photos, and OmniChat tells you if the chosen one can't. |
| PDF, Word, Excel and PowerPoint | The text. Pictures in them are left out, so a scanned document stays empty. Add photos of its pages instead. |
| Text files, such as CSV, Markdown or programs | The text |
| Links | The text of the page or PDF, without menus. It has to be public: pages that need a password stay closed, and some pages are put together by a program in the browser, so there is no text to read. |

- **Saving:** the photos and the texts are saved with the question in the database of OmniChat. They go along with every further question of the chat, and are deleted with it.
- **Limits:** a file can have up to 50 MB. Of a very long file or page, only the first 200,000 letters are used, and a question can't be longer than that. All chats, photos and files of a person together can take up 50 MB.
- **Costs:** photos and long texts use tokens, again with each further question of the chat. The line below an answer shows how many.
- **Links** are opened by the API, because a browser may not read other websites. It only opens addresses on the public internet, never one in its own network, and doesn't tell the website who is asking.

## Usage, limits and costs

OmniChat notes the tokens and the cost of every answer that goes through it. It can't know what other apps do with the same key. Each company tells something else:

| Company | Limits | Costs |
| --- | --- | --- |
| Claude | Requests and tokens per minute, with every answer | Tokens × price |
| OpenAI | Requests, and tokens per minute, with every answer | Tokens × price |
| Gemini | Only when a limit is reached. From then on, OmniChat counts your questions and tokens against it | Tokens × price |
| Groq | Requests per day and tokens per minute, with every answer | Tokens × price |
| Mistral | Whatever limits it sends with an answer, such as tokens per month | Tokens × price |
| DeepSeek | None, but it tells how much money is left | Tokens × price, which is twice as high at busy hours |
| Grok | Requests, and tokens per minute, with every answer | The exact cost, sent by Grok |
| OpenRouter | The spending limit of the key, and free questions per day | The exact cost, sent by OpenRouter |

- **Prices** are in `backend/app/usage/prices.json`, which is made from the list of [models.dev](https://models.dev/). Prices change, so update them now and then, look at the changes with `git diff`, and commit them:

  ```bash
  cd backend
  uv run python scripts/update_prices.py
  ```

- **Exchange rates** come from [Frankfurter](https://frankfurter.dev/), which collects the daily rates of central banks. The API asks for all of them at once and sends nothing about anybody. If the service can't be reached, it uses those saved in `backend/app/usage/rates.json`.
- **Estimates** have a “~” in front of them. When an answer is stopped or breaks off, no company says what it used, so OmniChat counts the tokens itself.
- **Free tiers:** with a free key of Gemini or Groq, the answers cost nothing. The amount shows what a paid key would cost.
- **Subscriptions** such as Claude Pro or ChatGPT Plus have limits of their own, also for Claude Code. No API key can read those.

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

The prices of the models are from [models.dev](https://github.com/anomalyco/models.dev) (MIT License), and the exchange rates from [Frankfurter](https://frankfurter.dev/). PDFs are read with [PDF.js](https://mozilla.github.io/pdf.js/) by Mozilla (Apache License 2.0).
