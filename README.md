# CampusConnect v2

**The autonomous AI event operations agent.**

> Organizers shouldn't chase people. CampusConnect watches the event, spots problems before anyone complains, and contacts the right people to help resolve them.

CampusConnect monitors event operations, detects disruptions, prioritizes incidents, coordinates participant outreach through voice and messaging, and records outcomes in a live operations board.

## MVP scenarios

### A. Team 12 — multi-party dispatch
1. Detect that Team 12 is below its minimum team size.
2. Contact the absent participant and collect their status/ETA.
3. Persist the result and update the incident.
4. Contact the team lead with the relevant update.
5. Request organizer approval for a high-impact decision, such as holding a judging slot.
6. Record the decision, notify the relevant people, and close or escalate the incident.

### B. Room change — fan-out dispatch
1. An organizer changes a room assignment.
2. Find teams affected by the change.
3. Prioritize them by presentation time and urgency.
4. Notify each team through an allowed channel.
5. Track delivery, responses, retries, and escalations.
6. Show progress on the Ops Board.

The initial environment uses synthetic event data. Real outbound calls are limited to consenting test participants.

## Architecture

- **Backend & event intelligence:** Python, FastAPI, PostgreSQL, SQLAlchemy, scheduler/worker.
- **AI & communications:** Twilio integration, Conversation Relay/Agent Connect where supported, and an LLM adapter.
- **Frontend:** React, TypeScript, Tailwind CSS.
- **Realtime:** FastAPI WebSockets.
- **Operations:** persisted dispatch jobs, incident timelines, idempotency, audit logs, and organizer approvals.

See:
- [Architecture](docs/architecture.md)
- [API contract](docs/api-contract.md)
- [Development workflow](docs/development-workflow.md)

## Team ownership

| Owner | Area |
|---|---|
| Member 1 — Backend & Event Intelligence | Database, FastAPI, watcher, incident detection, decision engine, dispatch orchestration, workflow APIs |
| Member 2 — AI Voice & Frontend | Twilio integration, AI conversations, outbound calls, notifications, React Ops Board, approval UI |

Both members must agree on API contract changes before merging integration work.

## Repository layout

```text
backend/    FastAPI application, database models, services, worker
frontend/   React Ops Board
docs/       Architecture, API contracts, development notes
```

## Local development

Prerequisites:
- Python 3.11+
- Node.js LTS
- PostgreSQL 15+
- Git

The exact setup commands will be added as the backend and frontend scaffolds are implemented. Start with the architecture and API contract documents.

## Security and testing rules

- Never commit API keys, Twilio Auth Tokens, database passwords, or personal participant data.
- Keep secrets in local `.env` files; commit only `.env.example`.
- Use synthetic participant records by default.
- Only place calls to people who have explicitly agreed to participate in testing.
- Disclose that the caller is an automated assistant.
- Enforce retry limits, quiet hours, opt-out handling, and human approval for high-impact actions.
- Do not mark an incident resolved until the required database changes and notifications have succeeded.
- Record workflow transitions and important decisions in an audit trail.

## Project status

Early development — shared repository and integration contracts are being established.
