# Development Workflow

## Ownership

- Member 1 — Backend & Event Intelligence: FastAPI routes, SQLite persistence, incident/dispatch state, idempotency, and organizer access control.
- Member 2 — AI Voice & Frontend: Twilio/conversation integration, voice experience, React dashboard, and frontend workflows.

The current MVP does not include an autonomous event watcher, scheduler/worker, or WebSocket event stream. Keep those clearly marked as planned until implemented and tested.

## Branches and pull requests

- Use the current repository default branch as the stable starting point unless the team explicitly coordinates an integration branch as the PR base.
- Feature branches should have descriptive names, for example feature/event-dispatch-expiry or feature/voice-dashboard.
- Do not assume old feature-branch names still exist. Fetch remote branches and confirm the intended base with the other member before rebasing or opening a PR.
- Pull the latest intended base branch before starting work.
- Push feature work to its own branch and open a PR against the agreed base.
- Keep PRs focused, with descriptive commits and a clear validation summary.
- Do not change a PR's base branch or merge an integration PR without coordinating with the other owner.

## Rules

1. Keep the implemented API contract in docs/api-contract.md synchronized with FastAPI routes and Pydantic request models.
2. Update docs/architecture.md when a capability changes from planned to implemented, or when runtime architecture changes.
3. Do not commit secrets, real participant data, local databases, virtual environments, dependency caches, or generated build files.
4. Use synthetic participant records for demo and test workflows.
5. Run backend tests and compile checks, plus the frontend production build, before requesting review.
6. Review integration-sensitive changes with the other member.
7. Merge only after the required CI checks pass and the PR has been reviewed.

## Local branch setup

~~~bash
git clone https://github.com/smayan123/campusconnect-v2.git
cd campusconnect-v2
git fetch origin

# Start from the repository's default branch
git switch main
git pull --ff-only origin main

# Create a descriptive feature branch
git switch -c feature/my-change
~~~

When integrating with another member's in-progress branch, fetch it and explicitly select it as the base only after agreement. The pull request should state why that base is required and the intended merge order.
