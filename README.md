# CampusConnect v2

**An event-operations assistant for campus events.**

CampusConnect gives organizers one place to track event incidents, participant responses, dispatch status, room changes, and approval-required follow-ups.

The current repository contains a working MVP built around synthetic event data. It is not yet a production autonomous watcher or real-world calling system.

## Current MVP

- FastAPI backend with persistent SQLite state.
- React, TypeScript, and Vite operations dashboard.
- Password-based administrator login with server-side SQLite sessions and CSRF protection.
- Event Intelligence workflows for seeding demo teams, creating incidents, queuing participant dispatches, and recording simulated responses.
- Idempotent dispatch creation with race-safe SQLite transactions.
- Automatic expiry for unattended queued dispatches (15-minute default) and ETA dispatches (reported ETA plus a 5-minute grace period). Help and clarification states remain open for organizer attention.
- Room-change fan-out with per-team acknowledgements and organizer-token protection.
- Twilio webhook signature validation for inbound voice callbacks; synchronous SQLite/business work in voice callbacks is offloaded from the event loop.
- Request-ID, Call-SID, and action-ID application logs for diagnosing webhook and action execution paths.
- Bounded pagination on list endpoints (default 50, maximum 200 per request) with total-count headers.
- Per-client Event API rate limiting (default 120 requests per 60-second window per worker).
- Mock action execution. Event dispatch endpoints do not send calls or SMS.

## Technology

| Area | Current implementation |
|---|---|
| Backend | Python, FastAPI, Pydantic |
| Persistence | SQLite |
| Frontend | React, TypeScript, Vite |
| Voice integration | Twilio webhook validation and mock action/call records |
| Event operations | FastAPI Event Intelligence router and dashboard |

PostgreSQL, SQLAlchemy, a background scheduler/worker, and WebSocket updates are **not** part of the current implementation. They remain possible future architecture choices, not prerequisites for running this MVP.

## Repository layout

~~~text
backend/    FastAPI app, SQLite persistence, tests, requirements
frontend/   React + TypeScript operations dashboard
docs/       Current API contract, architecture, workflow notes
~~~

## Run locally

Prerequisites: Python 3.11+, Node.js, and npm.

### Backend

From the repository root:

~~~bash
cp .env.example .env
cd backend
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
# Generate the administrator password hash; copy the printed hash into
# CAMPUSCONNECT_ADMIN_PASSWORD_HASH in the root .env file.
python -m app.auth
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --env-file ../.env
~~~

The API docs are available at http://127.0.0.1:8000/docs.

### Frontend

In a second terminal:

~~~bash
cd frontend
npm ci
npm run dev
~~~

Open the Vite URL shown in the terminal and sign in with the administrator password used to generate the configured hash. The password and CSRF token are kept in memory only; the browser receives an HttpOnly session cookie. No password or session identifier is stored in web storage or a Vite variable.

## Verify changes

~~~bash
cd backend
pytest -q
python -m compileall -q app
~~~

In another terminal:

~~~bash
cd frontend
npm ci
npm run build
~~~

## API and security

- The Event Intelligence API is mounted at /api/event; it does not use an /api/v1 prefix.
- Organizer APIs require a valid server-side browser session. Configure CAMPUSCONNECT_ADMIN_PASSWORD_HASH locally; login fails closed with HTTP 503 if it is unset.
- Session cookies are HttpOnly and SameSite=Strict, Secure by default in production, and expire after AUTH_SESSION_TTL_SECONDS. State-changing cookie-authenticated requests require a CSRF token and an allowed Origin.
- Twilio webhooks remain separate and require valid X-Twilio-Signature validation.
- Inbound Twilio voice callbacks validate X-Twilio-Signature using TWILIO_AUTH_TOKEN and PUBLIC_BASE_URL. Synchronous database and processing work runs on AnyIO worker threads, not the asyncio event loop.
- List endpoints accept limit and offset (default limit 50, maximum 200) and return X-Total-Count, X-Limit, and X-Offset headers while keeping the existing JSON-array response body.
- Event Intelligence routes are rate-limited per client IP (default 120 requests per 60 seconds per application worker); the in-memory limiter is a demo safeguard, not a shared multi-worker production limiter.
- Responses include X-Request-ID. Voice/action log records include request/call/action context.
- The included event records are synthetic. Mock action execution and event dispatch do not place real calls or send real messages.
- Never commit .env, credentials, real participant details, or the local SQLite database.

See [Backend setup and safety](backend/README.md), [API contract](docs/api-contract.md), and [Architecture](docs/architecture.md).

## Team ownership

| Owner | Area |
|---|---|
| Member 1 — Backend & Event Intelligence | SQLite persistence, FastAPI workflows, incident/dispatch state, organizer access control |
| Member 2 — AI Voice & Frontend | Twilio/conversation integration, React dashboard, voice experience |

## Project status

**Functional hackathon MVP; not production-ready.** The current demo supports persisted event workflows and mock communications. A production rollout still needs a monitored event watcher, durable background job processing, real notification delivery and callbacks, consent/opt-out and quiet-hour enforcement, deployment hardening, and operational review.
