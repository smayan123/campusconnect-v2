# CampusConnect v2 — Architecture

## Current implementation

CampusConnect is currently a single FastAPI application with a React/TypeScript dashboard. Persistent state is stored in SQLite. The current demo is intentionally synthetic and uses simulated participant responses and mock action execution.

| Component | Implemented responsibility |
|---|---|
| FastAPI application | Core call, voice, action, and event routes |
| SQLite | Persist calls, actions, teams, incidents, dispatches, and room changes |
| Event Intelligence router | Incident and dispatch workflows, response timelines, room-change fan-out |
| React/Vite dashboard | Event operations, AI tester, action queue, and organizer controls |
| Twilio webhook validation | Validate inbound voice callbacks using the configured auth token and public URL |
| Mock action execution | Persist simulated outcomes without dialing a phone number |

There is currently no PostgreSQL/SQLAlchemy persistence layer, independent scheduler or worker, or WebSocket event stream. Do not design frontend/backend integration around those unimplemented components.

## Event Intelligence workflow

### Missing participant

1. Organizer loads the synthetic demo teams.
2. The dashboard creates an incident for a team or participant.
3. The dispatch endpoint creates one persisted dispatch per incident, or reuses an existing one. SQLite BEGIN IMMEDIATE serializes duplicate requests across workers.
4. The organizer records a simulated participant response (ETA, arrived, or needs help).
5. Dispatch and incident statuses and timelines are updated together.
6. A team-lead follow-up can be created as an idempotent Pending Action Queue item. Organizer approval is required before the separate action workflow can proceed.

### Dispatch idempotency and expiry

- queued dispatches expire after 900 seconds by default if no participant response is recorded.
- eta_received dispatches expire after the reported ETA plus a 300-second grace period by default.
- Expiry is checked inside the same write transaction as a subsequent dispatch retry. The old record remains in history with status expired; a new dispatch may then be created.
- needs_help and needs_clarification remain unresolved until organizer action and are not automatically expired.
- arrived, closed, and resolved are terminal.

The defaults can be changed with EVENT_DISPATCH_QUEUE_TTL_SECONDS and EVENT_DISPATCH_ETA_GRACE_SECONDS.

### Room change

1. Organizer creates a room change.
2. The backend finds the affected teams in the old room and orders the notifications by presentation time.
3. One persisted notification record is created per affected team.
4. An organizer acknowledges each notification.
5. The room assignment is applied only once all selected notifications have been acknowledged. A stale acknowledgement cannot overwrite a newer room assignment.

## Authorization and data handling

- Administrator login verifies a locally configured scrypt password hash and issues a random, HttpOnly session cookie.
- Session identifiers are stored hashed in SQLite with server-side expiry. Organizer API writes require an in-memory CSRF token and an allowed Origin.
- Every `/api/event/*` route and other organizer-only API requires the same session dependency. Twilio webhooks remain authenticated independently by signature validation.
- Missing server configuration fails closed with HTTP 503; missing or invalid request credentials return HTTP 401.
- The dashboard keeps the token in component memory and sends it as a request header. It must not be exposed through a client-side build-time environment variable.
- Inbound Twilio voice callbacks validate X-Twilio-Signature; mock mode does not disable validation.
- Demo participant and team records are synthetic. Do not load production contact records into this MVP.

## Future work — not implemented

These are roadmap items, not existing runtime capabilities:

- A monitored event watcher that detects check-in gaps and schedule/room conflicts automatically.
- A durable background job runner for outbound dispatches, retries, deadlines, and delivery callbacks.
- Real voice/SMS delivery with verified consent, opt-out handling, quiet hours, retry budgets, and monitoring.
- WebSocket or server-sent-event updates for the operations dashboard.
- A production database and migration strategy if SQLite no longer meets deployment needs.
- Deployment-level authentication, role management, secret rotation, backups, and operational observability.

## Safety principles

- Use synthetic participants by default.
- Keep secrets out of source control.
- Require organizer approval for high-impact actions.
- Treat participant messages and model-produced values as untrusted input.
- Never mark a workflow resolved without persisting the corresponding state transition.
- Do not enable real-world contact until consent, opt-out, quiet-hour, rate-limit, and failure-handling controls are in place.
