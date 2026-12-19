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

The API docs are available at `http://127.0.0.1:8000/docs`.
The frontend should use `VITE_API_BASE_URL=http://127.0.0.1:8000`.

## Event intelligence demo

Seed the synthetic event data:

```bash
curl -X POST http://127.0.0.1:8000/api/event/seed-demo
```

Then:
1. GET `/api/event/teams` and locate Team 12 / participant P12-B.
2. POST `/api/event/incidents` with `{"team_id":"TEAM-12","participant_id":"P12-B","kind":"missing_participant","description":"Participant not at check-in","priority":1}`.
3. POST `/api/event/incidents/{incident_id}/dispatch`.
4. POST `/api/event/dispatches/{dispatch_id}/response` with `{"message":"Running late","eta":"1 hour 30 minutes"}`.
5. POST `/api/event/dispatches/{dispatch_id}/follow-up` to create an organizer-approval follow-up.
6. POST `/api/event/room-changes` with `{"old_room":"A-204","new_room":"C-301"}`; acknowledge each team dispatch using the returned IDs.

All event records are persisted in SQLite at `backend/app/campusconnect.db` (or `CAMPUSCONNECT_DB_PATH` if set). The seed endpoint is synthetic demo data only.

## Safety and call execution

Mock mode remains the default. Direct `/api/calls/outbound` requests are intentionally rejected because they bypass the organizer approval queue. Real calls must be initiated through an approved Action Queue item and require explicit confirmation when mock mode is disabled. Do not put Twilio credentials in source control; use environment variables.

## Notes

- Event intelligence uses deterministic rules and SQLite; it does not claim to be an LLM.
- Room-change notifications are persisted as pending dispatch records. This branch does not send bulk real SMS/calls.
- Before production use, configure Twilio request-signature validation, consent/opt-out policy, quiet hours, and delivery-status callbacks.
