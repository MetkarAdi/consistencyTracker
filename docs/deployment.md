# Deployment and operation

This project currently runs as a local prototype. The workspace selector is not
authentication. Do not
put personal data on a public deployment. An independent authentication, ownership
and security review is required before public use.

## Local development

In backend, create a virtual environment, install requirements and copy
`.env.example` to `.env`. Run:

```text
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

In frontend, copy `.env.example` to `.env.local`, run `npm install`, then
`npm run dev`. Open localhost:3000. The database migration initializes the personal workspace for new installations. The browser stores its outbox and downloaded topics locally.

## Vercel

Import the repository with `frontend` as the project root and select Next.js.
The build command is `npm run build`. Set `BACKEND_URL` to the deployed FastAPI
origin in the relevant Vercel environment before building. The Next.js rewrite
forwards `/api/backend/*` to that origin. See
[Next.js on Vercel](https://vercel.com/docs/frameworks/full-stack/nextjs) and
[Vercel environments](https://vercel.com/docs/deployments/environments).

## FastAPI hosting

Use a Python-compatible host with the `backend` directory as its working directory.
Install `requirements.txt`, run `python -m alembic upgrade head` as a release step,
and start:

```sh
uvicorn app.main:app --host 0.0.0.0 --port "$PORT"
```

Check `/health` and `/health/database` after startup. OCR additionally requires
Tesseract on the host. Review the host's request time limits for AI generation
and document processing. See [FastAPI server deployment](https://fastapi.tiangolo.com/deployment/manually/).

## Neon

Use the Neon PostgreSQL connection string as the backend `DATABASE_URL`.
The application converts the plain PostgreSQL scheme to the psycopg driver.
Run migrations against the intended database before starting the new release.
See [Neon SQLAlchemy](https://neon.com/docs/guides/sqlalchemy).

## Document storage, Groq and Gemini

New optional original documents are stored as binary data in the configured database.
Migration 0011 adds this capability and preserves existing external references.
It does not copy external files. Large documents consume database storage and backup space.
Original-file retrieval is not yet available in the UI or API.

The backend reads `GROQ_API_KEY` and `GEMINI_API_KEY` from its environment.
Configure either provider for AI features. Both may be configured for fallback.
The app uses the model names in `backend/app/ai.py`; check availability for
the deployed account. See [Groq](https://console.groq.com/docs/quickstart) and
[Gemini](https://ai.google.dev/gemini-api/docs).

## PWA and synchronization

On Android or desktop, open the app in a supported browser and use its install
or add-to-home-screen option. Installation and service workers require a
browser-supported secure context, normally HTTPS or localhost.

Activity & reminders provides local logging and a cloud outbox. The queue
retries when the app is open and connectivity returns. A revision conflict
requires choosing the local or cloud version. Sync covers activity logs and
reminders. Other workspace pages require a connection. An offline fallback
provides basic logging when navigation cannot reach the server.

Reminders are checked while the app is running. Browser suspension or closing
the app can delay or prevent notifications. There is no server push scheduler.
A browser may evict local data, so sync pending entries before clearing site data.

## Tests

From backend, run the relevant pytest suites with the virtual environment.
From frontend, run `npm run typecheck`, `npm run build`, then
`npx playwright install chromium` and `npm run test:e2e`.
The browser suite starts an isolated SQLite backend and tests desktop and
Pixel-sized Chromium layouts. This emulation does not replace testing on
physical Android and desktop devices.

Live deployments have not been verified by these tests.
Security and ownership testing has not been performed.
