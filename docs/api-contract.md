# CampusConnect v2 — API Contract (Draft)

This is the shared integration boundary for Member 1 (backend) and Member 2 (AI voice/frontend). Keep this document updated through reviewed commits.

Base URL during local development: `http://localhost:8000/api/v1`

## General conventions

- JSON request and response bodies.
- UUID strings for persistent resource IDs.
- Timestamps in ISO 8601 UTC.
- All state-changing operations must be authenticated in deployed environments.
- Use idempotency keys for incident and dispatch creation.
- Do not include secrets or unnecessary personal data in API payloads.

## Backend → AI/communications: create an interaction

`POST /dispatches/{dispatch_id}/interactions`

Example request:
```json
{
  "incident_id": "00000000-0000-4000-8000-000000000012",
  "dispatch_id": "00000000-0000-4000-8000-000000000112",
  "recipient_id": "00000000-0000-4000-8000-000000000045",
  "channel": "voice",
  "purpose": "missing_team_member",
  "context": {
    "event_name": "Campus TechFest",
    "team_name": "Team 12",
    "judging_slot": "10:30"
  },
  "callback_url": "https://backend.example.com/api/v1/interactions/callback"
}
```

The backend remains authoritative for recipient consent, contact permissions, quiet hours, retry budget, and approval requirements.

## AI/communications → Backend: interaction outcome

`POST /interactions/{interaction_id}/outcome`

Example request:
```json
{
  "status": "completed",
  "outcome": "participant_delayed",
  "structured_data": {
    "eta_minutes": 20,
    "team_name_confirmed": "Team 12"
  },
  "requires_human_follow_up": false,
  "summary": "Participant reported being delayed in traffic and expects to arrive in 20 minutes."
}
```

Allowed outcome values will be formalized in Pydantic enums during implementation. LLM-produced values must be validated before any database change.

## Organizer approval

`POST /incidents/{incident_id}/approval-requests`

Creates an approval request for a restricted action, such as holding a judging slot.

`POST /approvals/{approval_id}/decision`

Example request:
```json
{
  "decision": "approved",
  "comment": "Hold the slot for up to 20 minutes."
}
```

Only an authenticated organizer may approve or reject. Approval must be recorded with the actor and timestamp.

## Room-change trigger

`POST /events/{event_id}/room-changes`

Example request:
```json
{
  "old_room_id": "hall-a",
  "new_room_id": "hall-c",
  "effective_at": "2026-12-20T09:30:00Z",
  "reason": "Venue capacity adjustment"
}
```

The backend finds affected teams and creates one dispatch item per affected team.

## Dashboard endpoints (planned)

- `GET /events/{event_id}/ops-board`
- `GET /incidents?event_id={event_id}`
- `GET /incidents/{incident_id}`
- `GET /dispatches?incident_id={incident_id}`
- `GET /calls?incident_id={incident_id}`
- `POST /incidents/{incident_id}/retry` (subject to policy checks)

## Realtime events (planned)

WebSocket: `/api/v1/ws/events/{event_id}`

Initial event names:
- `incident.detected`
- `incident.updated`
- `dispatch.created`
- `dispatch.status_changed`
- `interaction.started`
- `interaction.completed`
- `approval.requested`
- `approval.decided`
- `room_change.progress`

## Important boundary

Member 2 owns Twilio and the conversation experience. Member 1 owns workflow state, authorization, database writes, policy enforcement, and incident resolution. Member 2 returns structured interaction outcomes; Member 1 validates and applies them.
