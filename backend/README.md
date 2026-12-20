# CampusConnect backend

## Run locally

From the repository root:

```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs` for API documentation. Set frontend `VITE_API_BASE_URL=http://127.0.0.1:8000`.

For local secrets, copy the root template and load it explicitly when starting
Uvicorn:

```bash
# From the backend directory
cp ../.env.example ../.env
# Add a long random value for CAMPUSCONNECT_ORGANIZER_TOKEN in ../.env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --env-file ../.env
```

The organizer token is required by the Event Intelligence room-acknowledgement
screen. Enter the same value in its password field; do not add it to a
`VITE_` variable or commit the private `.env` file.

## Event intelligence demo

1. POST `/api/event/seed-demo` to create synthetic teams and participants.
2. GET `/api/event/teams`; Team 12's absent participant is `P12-B`.
3. POST `/api/event/incidents` with `{"team_id":"TEAM-12","participant_id":"P12-B","kind":"missing_participant","description":"Participant missing at check-in","priority":1}`.
4. POST `/api/event/incidents/{incident_id}/dispatch`.
5. POST `/api/event/dispatches/{dispatch_id}/response` with `{"message":"Running late","eta":"1 hour 30 minutes"}`.
6. POST `/api/event/dispatches/{dispatch_id}/follow-up`. This creates a persisted Pending Action Queue item requiring organizer approval.
7. POST `/api/event/room-changes` with `{"old_room":"A-204","new_room":"C-301"}`; acknowledge returned team dispatches with `/api/event/room-changes/{change_id}/ack/{dispatch_id}`.

## Organizer acknowledgement security

Room-change acknowledgements require a server-side organizer credential. Set
`CAMPUSCONNECT_ORGANIZER_TOKEN` in the backend environment to a long random
secret before running the API. Never commit the value or expose it through a
frontend `VITE_` variable. The Event Intelligence screen asks the organizer
to enter the token when recording acknowledgements; it is held only in page
memory and sent in the `X-Organizer-Token` request header. The API ignores
caller-supplied `acknowledged_by` values and records the authenticated
organizer role. A missing server secret returns HTTP 503; an incorrect token
returns HTTP 401.

## Safety

Mock calls remain enabled by default. Direct outbound calls are rejected when real-call mode is enabled; real contact must go through organizer approval. Event dispatch and room-change fan-out create persisted queue records and do not independently send real calls or SMS. Keep Twilio credentials in environment variables, never source control. Before real deployment add Twilio signature validation, consent/opt-out handling, quiet hours, delivery callbacks and retry caps.

SQLite defaults to `backend/app/campusconnect.db`; set `CAMPUSCONNECT_DB_PATH` to override the event-intelligence database path. The core API and event-intelligence router currently use the same default database location.
