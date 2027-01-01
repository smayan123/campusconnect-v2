# CampusConnect v2 — Implemented API Contract

This document describes the Event Intelligence routes currently implemented by the FastAPI backend. It replaces the earlier aspirational /api/v1 draft.

## Base URL and conventions

- Local base URL: http://127.0.0.1:8000
- Event route prefix: /api/event
- Request and response bodies use JSON.
- IDs are prefixed strings such as INC-..., DSP-..., and ROOM-...; they are not UUIDs.
- Timestamps are ISO 8601 strings in UTC.
- State is persisted in SQLite.
- The event demo uses synthetic participant and team records.

## Pagination and rate limiting

List endpoints accept `limit` (default 50, minimum 1, maximum 200) and `offset` (default 0, minimum 0). The JSON response remains an array for frontend compatibility. Each paginated response includes `X-Total-Count`, `X-Limit`, and `X-Offset` headers. This applies to `/api/event/teams`, `/api/event/incidents`, `/api/event/dispatches`, `/api/event/room-changes`, and the core `/api/calls`, `/api/actions`, `/api/incidents`, `/api/room-changes`, `/api/voice/outcomes`, `/api/voice/sessions`, and `/api/participant-responses` lists.

Event Intelligence routes are rate-limited by client IP. Defaults are 120 requests per 60-second window per application worker. Excess requests receive HTTP 429 and `Retry-After`. The limiter is process-local; use a shared limiter or gateway for multi-worker production deployments.

Every response includes `X-Request-ID`. Voice and action execution logs include workflow identifiers for troubleshooting.

## Authentication

Administrator authentication uses a password verifier in `CAMPUSCONNECT_ADMIN_PASSWORD_HASH`. Generate it in the backend directory with `python -m app.auth`; the command prompts for a password and prints a scrypt hash. The server does not accept a plaintext password configuration. Missing or invalid password configuration makes login fail closed with HTTP 503.

| Method | Path | Purpose |
|---|---|---|
| POST | /api/auth/login | Verify the administrator password and issue a server-side session cookie and CSRF token. |
| GET | /api/auth/session | Restore a valid session and return its CSRF token and expiry. |
| POST | /api/auth/logout | Invalidate the current server-side session. |

All organizer APIs, including every `/api/event/*` endpoint and read-only organizer data, require the HttpOnly session cookie. State-changing cookie-authenticated requests require `X-CSRF-Token` and an allowed `Origin`. The frontend sends cookies with `credentials: include` and keeps the CSRF token only in memory. Sessions are stored in SQLite and expire according to `AUTH_SESSION_TTL_SECONDS` (default 8 hours).

Twilio webhook authentication stays independent: POST voice callbacks require a valid `X-Twilio-Signature` and do not require a browser session.

## Event and team data

| Method | Path | Purpose |
|---|---|---|
| POST | /api/event/seed-demo | Idempotently seed the synthetic demo teams if they do not already exist. |
| GET | /api/event/teams | List seeded teams and their participant records. |
| GET | /api/event/summary | Return dashboard counts for teams, incidents, dispatches, and room acknowledgements. |

POST /api/event/seed-demo returns success, teams_seeded, and mode. It does not contact participants.

## Incidents and participant dispatches

| Method | Path | Purpose |
|---|---|---|
| POST | /api/event/incidents | Create an incident for a team or participant. |
| GET | /api/event/incidents | List incidents and their timelines. |
| POST | /api/event/incidents/{incident_id}/dispatch | Queue or reuse the dispatch associated with an incident. |
| GET | /api/event/dispatches | List dispatches and their timelines. |
| POST | /api/event/dispatches/{dispatch_id}/response | Record a participant response and update dispatch/incident state. |
| POST | /api/event/dispatches/{dispatch_id}/follow-up | Create or return the idempotent team-lead follow-up action. |

### Create an incident

POST /api/event/incidents

Required JSON fields:
- team_id: existing team ID.
- description: non-empty incident description.

Optional fields:
- participant_id: participant belonging to the selected team, or null.
- kind: defaults to missing_participant.
- priority: integer from 1 (highest) to 5 (lowest), default 2.

### Queue a dispatch

POST /api/event/incidents/{incident_id}/dispatch

No request body is required. The response includes:
- dispatch: the persisted dispatch record.
- dispatch_reused: whether an existing dispatch was returned.
- call_mode: mock_or_manual.
- note: confirms that the endpoint only queues work and sends no call or SMS.

Concurrent retries are serialized in SQLite. An unresolved help/clarification dispatch is reused rather than hidden by another dispatch's arrival. A completed dispatch remains terminal.

### Record a participant response

POST /api/event/dispatches/{dispatch_id}/response

JSON fields:
- message: free-text response, default empty.
- eta: optional ETA text.
- arrived: boolean, default false.
- needs_help: boolean, default false.

The response is added to the dispatch timeline. Explicit ETAs are parsed into minutes. Arrival is terminal for that dispatch; needs_help and needs_clarification remain organizer-attention states.

### Dispatch expiry policy

- A queued dispatch expires after EVENT_DISPATCH_QUEUE_TTL_SECONDS (default 900, or 15 minutes) without a participant response.
- An eta_received dispatch expires after its recorded ETA plus EVENT_DISPATCH_ETA_GRACE_SECONDS (default 300, or 5 minutes).
- Expiry is evaluated transactionally when the incident is dispatched again. The stale record is retained with status expired and a timeline entry; a fresh dispatch can then be queued.
- needs_help and needs_clarification do not auto-expire. They remain visible for organizer action.
- arrived, closed, and resolved remain terminal and are not reopened by a retry.

POST /api/event/dispatches/{dispatch_id}/follow-up creates a persisted Pending Action Queue item only once per dispatch. The endpoint does not contact the team lead; a separate organizer approval/action workflow is required.

## Room-change fan-out

| Method | Path | Purpose |
|---|---|---|
| POST | /api/event/room-changes | Create a room-change record and one notification record per selected affected team. |
| GET | /api/event/room-changes | List room changes and notification acknowledgement status. |
| POST | /api/event/room-changes/{change_id}/ack/{dispatch_id} | Record an organizer acknowledgement. |

POST /api/event/room-changes accepts:
- old_room and new_room: required non-empty room names; they must differ.
- affected_team_ids: optional list. Omit or use null to select all teams in the old room; use [] to select none.
- reason: optional text, default Room change.

The response contains the room-change ID, status, counts, and per-team notification records. A room move is applied only when all selected notifications are acknowledged. The acknowledgement body may contain acknowledged_by for compatibility, but the backend ignores caller-supplied identity and records the authenticated organizer role.

## Scope and non-goals

- There is no /api/v1 namespace, UUID contract, interactions callback route, approval-request route, or WebSocket route in this Event Intelligence API.
- Event dispatch and room-change routes persist workflow records; they do not send real calls or SMS.
- The event data is synthetic. The API and mock communications flow are a hackathon MVP, not a production notification platform.
- Other core voice, action, and call endpoints are documented by the running FastAPI OpenAPI page at /docs.
