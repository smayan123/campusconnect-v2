# CampusConnect v2 — Architecture

## Design principles

1. One modular FastAPI backend initially; do not split into microservices prematurely.
2. PostgreSQL is the source of truth for events, incidents, dispatches, approvals, and audit history.
3. The event watcher detects gaps; deterministic policy code ranks/prioritizes them.
4. The LLM handles natural-language conversation and returns structured outcomes. It does not authorize restricted actions.
5. Dispatch workflows are persisted and resumable after process restarts.
6. Calls and messages require consent, channel availability, retry limits, and quiet-hour checks.
7. High-impact actions require an organizer approval recorded in the application.

## Logical components

### Backend & Event Intelligence — Member 1
- Event and participant APIs
- PostgreSQL schema and migrations
- Event watcher and incident detection
- Deterministic decision/policy engine
- Dispatch workflow state machine
- Approval and audit APIs
- Worker/scheduler and WebSocket event publishing

### AI Voice & Frontend — Member 2
- Twilio voice/messaging integration
- Conversation Relay / Agent Connect adapter, subject to account and region support
- LLM conversation handler and structured tool results
- Call lifecycle callbacks and conversation summaries
- React Ops Board and organizer approval interface
- Realtime dashboard client

## Scenario A — Team 12 multi-party dispatch

1. Watcher detects a team below its configured minimum size.
2. Create an incident with a stable incident ID and idempotency key.
3. Policy engine selects the participant to contact and allowed contact method.
4. Dispatch worker requests an outbound interaction.
5. Conversation handler returns a structured outcome (for example, delayed with ETA).
6. Backend validates and persists the outcome.
7. Dispatch state advances and the team lead is contacted.
8. If holding a judging slot is proposed, pause for organizer approval.
9. Record approval/rejection, notify relevant parties, and close or escalate the incident.

## Scenario B — Room-change fan-out

1. Organizer changes a room assignment through an authenticated API.
2. Persist the change and create a room-change incident in the same transaction where practical.
3. Find affected teams and order them by presentation time/urgency.
4. Create one dispatch item per team.
5. Worker sends notifications through configured, available channels.
6. Track sent/delivered/failed/acknowledged states and bounded retries.
7. Escalate unresolved notifications and update the Ops Board in realtime.

## Runtime processes

- API process: FastAPI HTTP endpoints and WebSocket connections.
- Worker process: watcher/scheduler and dispatch queue processing.
- PostgreSQL: persistent application and workflow state.

For local MVP development, the worker queue can be PostgreSQL-backed. Add Redis or a dedicated broker only if testing demonstrates a need.

## Safety and reliability

- Never store real credentials in the repository.
- Use synthetic records for the simulated event.
- Call only consenting test participants.
- Disclose that the caller is an automated assistant.
- Apply quiet hours, opt-out checks, retry budgets, and rate limits.
- Do not release a judging slot or make another high-impact change without organizer approval.
- Use idempotency keys for incident creation and outbound dispatch requests.
- Store state transitions and approvals in an audit log.
- Treat call transcripts and LLM outputs as untrusted input; validate against server-side rules.
