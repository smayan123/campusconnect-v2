# Development Workflow

## Ownership

- Member 1 — Backend & Event Intelligence: database, FastAPI, watcher, incident detection, decision engine, dispatch orchestration, workflow APIs.
- Member 2 — AI Voice & Frontend: Twilio integration, AI conversation handling, outbound calls, messaging, React Ops Board, approval UI.

## Branches

- `main`: integrated, stable work.
- `backend-event-intelligence`: Member 1 feature branch.
- `ai-voice-frontend`: Member 2 feature branch.

## Rules

1. Pull the latest `main` before starting a task.
2. Commit small, focused changes with descriptive messages.
3. Push only to your own branch.
4. Open a pull request into `main` for review.
5. Do not commit secrets, real participant data, local databases, or generated build files.
6. Coordinate API contract changes in `docs/api-contract.md`.
7. Merge only after the relevant tests pass and the other member has reviewed integration-sensitive changes.

## Local branch setup

```bash
git clone https://github.com/smayan123/campusconnect-v2.git
cd campusconnect-v2

# Member 1
git switch -c backend-event-intelligence

# Member 2 (from a fresh clone, or after fetching)
git fetch origin
git switch --track origin/ai-voice-frontend
```

The repository owner should invite the second member through GitHub Settings → Collaborators and teams.
