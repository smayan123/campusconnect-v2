# CampusConnect backend

## Run locally

From the repository root:

~~~bash
cp .env.example .env
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# Generate an administrator password hash; copy the printed hash into the
# root .env value for CAMPUSCONNECT_ADMIN_PASSWORD_HASH.
python -m app.auth
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --env-file ../.env
~~~

Open http://127.0.0.1:8000/docs for the live OpenAPI schema. Set frontend VITE_API_BASE_URL=http://127.0.0.1:8000 only when the frontend needs a non-default API origin.

The backend uses SQLite by default at backend/app/campusconnect.db. The core API and Event Intelligence router use the same default database location. Set CAMPUSCONNECT_DB_PATH only when you need to override the event database location.

## Event Intelligence demo

All Event Intelligence routes require an authenticated administrator session. Login uses a password hash configured in the backend environment; API requests use an HttpOnly cookie and CSRF protection.

1. Log in with the administrator password configured locally.
2. POST /api/event/seed-demo to create the synthetic teams and participants.
3. GET /api/event/teams; Team 12's absent participant is P12-B.
4. POST /api/event/incidents with {"team_id":"TEAM-12","participant_id":"P12-B","kind":"missing_participant","description":"Participant missing at check-in","priority":1}.
5. POST /api/event/incidents/{incident_id}/dispatch.
6. POST /api/event/dispatches/{dispatch_id}/response with {"message":"Running late","eta":"1 hour 30 minutes"}.
7. POST /api/event/dispatches/{dispatch_id}/follow-up. This creates a persisted Pending Action Queue item requiring organizer approval.
8. POST /api/event/room-changes with {"old_room":"A-204","new_room":"C-301"}; acknowledge returned team dispatches with /api/event/room-changes/{change_id}/ack/{dispatch_id}.

The complete implemented route list and request models are in ../docs/api-contract.md.

## Administrator login and sessions

Generate a password hash from the backend directory with `python -m app.auth`. The command prompts twice without echoing the password and prints a scrypt verifier. Set that value as `CAMPUSCONNECT_ADMIN_PASSWORD_HASH` in the root `.env`; do not set the plaintext password in any environment variable. The server fails closed when the hash is absent or invalid.

Sessions are random opaque identifiers stored hashed in SQLite, with server-side expiry controlled by `AUTH_SESSION_TTL_SECONDS` (default 8 hours). The cookie is HttpOnly and SameSite=Strict; Secure defaults on in production. The frontend keeps the CSRF token in memory and sends it on state-changing requests. Browser writes also require an allowed Origin. No session signing key is needed because the random session identifiers are validated against the server-side session table.

The API provides `POST /api/auth/login`, `GET /api/auth/session`, and `POST /api/auth/logout`. Do not store passwords, session IDs, or CSRF tokens in localStorage or sessionStorage. The room acknowledgement API ignores caller-supplied `acknowledged_by` identity and records the authenticated organizer role.

## Dispatch lifecycle

- Unanswered queued dispatches expire after EVENT_DISPATCH_QUEUE_TTL_SECONDS (default 900 seconds).
- eta_received dispatches expire after the reported ETA plus EVENT_DISPATCH_ETA_GRACE_SECONDS (default 300 seconds).
- Expired records remain in SQLite with a dispatch_expired timeline event. A subsequent dispatch request can create a fresh dispatch.
- needs_help and needs_clarification are not auto-expired; they remain open for an organizer.
- arrived, closed, and resolved remain terminal.

These rules are evaluated when dispatch is retried; there is no independent background expiry worker.

## Voice webhook concurrency and application logs

The POST voice routes remain async so FastAPI can parse form data and validate Twilio signatures. Their synchronous voice processing and SQLite reads/writes are dispatched through AnyIO worker threads; they do not execute blocking SQLite work on the event loop. Request logs carry an X-Request-ID, and voice/action execution logs include CallSid or action ID context. SQLite rollback failures and transaction errors are logged with stack traces. Set LOG_LEVEL to DEBUG, INFO, WARNING, or ERROR (default INFO).

## Pagination and Event API rate limit

All list endpoints accept `limit` (default 50, range 1–200) and `offset` (default 0, non-negative). They retain their existing JSON-array response shape and expose `X-Total-Count`, `X-Limit`, and `X-Offset` response headers. The dashboard can request the first 50 records by default; clients needing older records can increment offset.

The `/api/event/*` endpoints are rate-limited by client IP. Defaults are `EVENT_API_RATE_LIMIT_PER_MINUTE=120` and `EVENT_API_RATE_WINDOW_SECONDS=60`. A limited request returns HTTP 429 with `Retry-After`. The limiter is in-memory and per application worker. That is suitable as a hackathon safeguard; production multi-worker deployments should use a shared store such as Redis or an API gateway.

## Twilio webhook configuration

Set TWILIO_AUTH_TOKEN and PUBLIC_BASE_URL before configuring Twilio voice callbacks. The POST endpoints /api/voice/incoming, /api/voice/respond, and /api/voice/eta validate the X-Twilio-Signature header against the public webhook URL and form fields. Requests fail closed when the auth token is missing or the signature is invalid. **This validation is required even in mock-call mode; mock mode does not bypass inbound webhook signature checks.**

TWILIO_FROM_NUMBER is the documented sender variable; TWILIO_PHONE_NUMBER remains supported as a compatibility alias. The outbound voice URL defaults to PUBLIC_BASE_URL/api/voice/incoming; TWILIO_VOICE_URL can override it.

## Safety and current limitations

- Mock calls remain enabled by default. The action-execution endpoint creates unique mock call records and rejects requests that attempt to confirm a real call.
- Event dispatch and room-change fan-out create persisted queue records. They do not independently send real calls or SMS.
- Use only synthetic participant records in the demo. Keep Twilio credentials and password configuration in environment variables, never source control.
- Real calling or messaging requires explicit operational review, consent and opt-out handling, quiet hours, delivery callbacks, retry caps, and monitoring.
- The current MVP has no independent event watcher, scheduler/worker, WebSocket event stream, or PostgreSQL deployment.
