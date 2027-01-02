"""Persistent, transaction-safe event-intelligence workflows for CampusConnect.

The event engine stores synthetic event state in SQLite. It queues work and
records participant responses; it never places a real phone call.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator

from app.auth import require_authenticated_session

router = APIRouter(
    tags=["event intelligence"],
    dependencies=[Depends(require_authenticated_session)],
)
DB_PATH = Path(os.getenv(
    "CAMPUSCONNECT_DB_PATH",
    str(Path(__file__).resolve().parent / "campusconnect.db"),
))


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=30, isolation_level="DEFERRED")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db() -> None:
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS event_teams (
            id TEXT PRIMARY KEY, data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_incidents (
            id TEXT PRIMARY KEY, data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_dispatches (
            id TEXT PRIMARY KEY, incident_id TEXT, data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_room_changes (
            id TEXT PRIMARY KEY, data TEXT NOT NULL
        );
        -- Event follow-ups must work even when this module uses a fresh DB.
        CREATE TABLE IF NOT EXISTS actions (
            action_id TEXT PRIMARY KEY, data TEXT NOT NULL
        );
        """)



def _allowed_table(table: str) -> None:
    if table not in {
        "event_teams", "event_incidents", "event_dispatches",
        "event_room_changes", "actions",
    }:
        raise ValueError("Unsupported table")


def put(table: str, key: str, value: dict[str, Any]) -> None:
    _allowed_table(table)
    with connect() as db:
        if table == "event_dispatches":
            db.execute(
                "INSERT INTO event_dispatches(id, incident_id, data) VALUES(?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET incident_id=excluded.incident_id, data=excluded.data",
                (key, value.get("incident_id"), json.dumps(value)),
            )
        elif table == "actions":
            db.execute(
                "INSERT INTO actions(action_id,data) VALUES(?,?) "
                "ON CONFLICT(action_id) DO UPDATE SET data=excluded.data",
                (key, json.dumps(value)),
            )
        else:
            db.execute(
                f"INSERT INTO {table}(id,data) VALUES(?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                (key, json.dumps(value)),
            )


def all_rows(table: str) -> list[dict[str, Any]]:
    _allowed_table(table)
    with connect() as db:
        rows = db.execute(
            f"SELECT data FROM {table} ORDER BY rowid DESC"
        ).fetchall()
    return [json.loads(row["data"]) for row in rows]


def _read_page(
    table: str, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    """Return a bounded page and total count for an Event Intelligence list."""
    _allowed_table(table)
    with connect() as db:
        total = db.execute(
            f"SELECT COUNT(*) AS total FROM {table}"
        ).fetchone()["total"]
        rows = db.execute(
            f"SELECT data FROM {table} ORDER BY rowid DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [json.loads(row["data"]) for row in rows], int(total)


def _set_page_headers(
    response: Response | None, total: int, limit: int, offset: int
) -> None:
    # HTTP requests receive pagination metadata; direct service/test calls
    # may omit FastAPI's injected Response object.
    if response is None:
        return
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Limit"] = str(limit)
    response.headers["X-Offset"] = str(offset)

def get_row(table: str, item_id: str) -> dict[str, Any] | None:
    _allowed_table(table)
    key = "action_id" if table == "actions" else "id"
    with connect() as db:
        row = db.execute(
            f"SELECT data FROM {table} WHERE {key}=?", (item_id,)
        ).fetchone()
    return json.loads(row["data"]) if row else None


def _read_json(db: sqlite3.Connection, table: str, key: str) -> dict[str, Any] | None:
    _allowed_table(table)
    column = "action_id" if table == "actions" else "id"
    row = db.execute(
        f"SELECT data FROM {table} WHERE {column}=?", (key,)
    ).fetchone()
    return json.loads(row["data"]) if row else None


def _write_json(db: sqlite3.Connection, table: str, key: str, value: dict[str, Any]) -> None:
    _allowed_table(table)
    if table == "event_dispatches":
        db.execute(
            "INSERT INTO event_dispatches(id,incident_id,data) VALUES(?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET incident_id=excluded.incident_id,data=excluded.data",
            (key, value.get("incident_id"), json.dumps(value)),
        )
    elif table == "actions":
        db.execute(
            "INSERT INTO actions(action_id,data) VALUES(?,?) "
            "ON CONFLICT(action_id) DO UPDATE SET data=excluded.data",
            (key, json.dumps(value)),
        )
    else:
        db.execute(
            f"INSERT INTO {table}(id,data) VALUES(?,?) "
            "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
            (key, json.dumps(value)),
        )


class IncidentCreate(BaseModel):
    team_id: str = Field(min_length=1)
    participant_id: str | None = None
    kind: str = Field(default="missing_participant", min_length=1)
    description: str = Field(min_length=1)
    priority: int = Field(default=2, ge=1, le=5)


class DispatchResponse(BaseModel):
    message: str = ""
    eta: str | None = None
    arrived: bool = False
    needs_help: bool = False


class RoomChangeCreate(BaseModel):
    old_room: str = Field(min_length=1)
    new_room: str = Field(min_length=1)
    # None means everyone in old_room; [] explicitly means nobody.
    affected_team_ids: list[str] | None = None
    reason: str = "Room change"

    @field_validator("old_room", "new_room")
    @classmethod
    def normalize_room(cls, value: str) -> str:
        return value.strip()


class AcknowledgeRequest(BaseModel):
    # Retained for API compatibility; the server never trusts this caller-supplied identity.
    acknowledged_by: str = Field(default="team lead", min_length=1)


class RoomNotificationAttempt(BaseModel):
    outcome: Literal["no_answer", "acknowledged"]
    force: bool = False


def parse_eta_minutes(text: str | None) -> int | None:
    """Parse explicit ETAs; reject room numbers, times-of-day and seconds."""
    if not text:
        return None
    s = text.lower().replace("’", "'").strip()
    if re.search(r"\b(seconds?|secs?)\b", s):
        return None

    words = {
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
        "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "fifteen": 15, "twenty five": 25, "twenty": 20, "thirty": 30, "forty": 40,
        "forty five": 45, "sixty": 60,
    }
    for phrase, number in sorted(words.items(), key=lambda item: -len(item[0])):
        s = re.sub(rf"\b{re.escape(phrase)}\b", str(number), s)

    hours = re.search(r"\b(\d+(?:\.\d+)?)\s*(hours?|hrs?)\b", s)
    minutes = re.search(r"\b(\d+(?:\.\d+)?)\s*(minutes?|mins?)\b", s)
    if hours or minutes:
        try:
            total = Decimal("0")
            if hours:
                total += Decimal(hours.group(1)) * Decimal(60)
            if minutes:
                total += Decimal(minutes.group(1))
            if not total.is_finite() or total <= 0 or total > Decimal(24 * 60):
                return None
            rounded = int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        except (InvalidOperation, ValueError, OverflowError):
            return None
        return rounded if 0 < rounded <= 24 * 60 else None

    # Bare values are accepted only after explicit ETA context and only when
    # they are not part of a clock time or another unit.
    if re.search(r"\b(room|hall|block|floor)\b", s):
        return None
    bare = re.search(
        r"\b(?:in|within|after)\s+(\d{1,3})(?![\w:])"
        r"(?!\s*(?:am|pm|days?|hours?|hrs?|minutes?|mins?|seconds?|secs?|weeks?|months?|years?))",
        s,
    )
    if bare:
        value = int(bare.group(1))
        return value if 0 < value <= 240 else None
    return None


def _incident_status(dispatches: list[dict[str, Any]]) -> str:
    """Keep an incident open while any dispatch still needs attention."""
    if not dispatches:
        return "open"

    statuses = {item.get("status") for item in dispatches}
    # An unresolved attention state must win over another dispatch's arrival.
    for status in ("needs_help", "needs_clarification", "eta_received"):
        if status in statuses:
            return status

    terminal_statuses = {"arrived", "closed", "resolved", "expired"}
    if any(status not in terminal_statuses for status in statuses):
        return "contact_pending"

    if "arrived" in statuses:
        return "arrived"
    if statuses & {"closed", "resolved"}:
        return "resolved"
    # Expiry means another outreach attempt may be queued; it is not resolution.
    return "open"


def _positive_env_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return value if value > 0 else default
    except (TypeError, ValueError):
        return default


def _parse_timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _dispatch_expiry_at(dispatch: dict[str, Any]) -> datetime | None:
    """Return the expiry deadline for unattended queued and ETA dispatches."""
    status = dispatch.get("status")
    if status == "queued":
        started_at = _parse_timestamp(dispatch.get("created_at"))
        ttl_seconds = _positive_env_int("EVENT_DISPATCH_QUEUE_TTL_SECONDS", 900)
    elif status == "eta_received":
        eta_timestamp = dispatch.get("eta_received_at")
        if not eta_timestamp:
            # Older records may predate eta_received_at. Recover the original
            # participant response time rather than using later follow-up activity.
            for entry in reversed(dispatch.get("timeline", [])):
                if (
                    entry.get("event") == "participant_response"
                    and isinstance(entry.get("eta_minutes"), int)
                    and entry["eta_minutes"] > 0
                ):
                    eta_timestamp = entry.get("at")
                    break
        started_at = _parse_timestamp(eta_timestamp or dispatch.get("updated_at"))
        eta_minutes = dispatch.get("eta_minutes")
        if not isinstance(eta_minutes, int) or eta_minutes <= 0:
            return None
        ttl_seconds = (
            eta_minutes * 60
            + _positive_env_int("EVENT_DISPATCH_ETA_GRACE_SECONDS", 300)
        )
    else:
        return None

    return started_at + timedelta(seconds=ttl_seconds) if started_at else None


def _expire_stale_dispatch(dispatch: dict[str, Any], current_time: datetime) -> bool:
    deadline = _dispatch_expiry_at(dispatch)
    if deadline is None or deadline > current_time:
        return False

    expired_at = current_time.isoformat()
    previous_status = dispatch.get("status")
    dispatch["status"] = "expired"
    dispatch["expired_at"] = expired_at
    dispatch["updated_at"] = expired_at
    dispatch.setdefault("timeline", []).append({
        "event": "dispatch_expired",
        "previous_status": previous_status,
        "at": expired_at,
    })
    return True


@router.post("/api/event/seed-demo")
def seed_demo() -> dict[str, Any]:
    """Idempotently seed a small synthetic event for the judging demo."""
    teams = [
        {"id": "TEAM-12", "name": "Team 12", "lead_name": "Aarav",
         "lead_phone": "+910000000012", "presentation_at": "14:30",
         "room": "A-204", "participants": [
             {"id": "P12-A", "name": "Riya", "phone": "+910000000121", "status": "present"},
             {"id": "P12-B", "name": "Kabir", "phone": "+910000000122", "status": "missing"}]},
        {"id": "TEAM-08", "name": "Team 08", "lead_name": "Meera",
         "lead_phone": "+910000000008", "presentation_at": "13:45",
         "room": "B-105", "participants": [
             {"id": "P08-A", "name": "Dev", "phone": "+910000000081", "status": "present"}]},
        {"id": "TEAM-04", "name": "Team 04", "lead_name": "Ishaan",
         "lead_phone": "+910000000004", "presentation_at": "15:00",
         "room": "C-302", "participants": [
             {"id": "P04-A", "name": "Anya", "phone": "+910000000041", "status": "present"}]},
    ]
    for team in teams:
        if get_row("event_teams", team["id"]) is None:
            put("event_teams", team["id"], team)
    return {"success": True, "teams_seeded": len(teams), "mode": "synthetic_demo"}


@router.get("/api/event/teams")
def list_teams(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, Any]]:
    rows, total = _read_page("event_teams", limit, offset)
    _set_page_headers(response, total, limit, offset)
    return rows


@router.get("/api/event/incidents")
def list_incidents(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, Any]]:
    rows, total = _read_page("event_incidents", limit, offset)
    _set_page_headers(response, total, limit, offset)
    return rows


@router.post("/api/event/incidents")
def create_incident(data: IncidentCreate) -> dict[str, Any]:
    with connect() as db:
        # Serialize duplicate detection and creation across organizer requests.
        db.execute("BEGIN IMMEDIATE")
        team = _read_json(db, "event_teams", data.team_id)
        if not team:
            raise HTTPException(404, "Team not found")
        participant = next(
            (p for p in team.get("participants", []) if p.get("id") == data.participant_id),
            None,
        )
        if data.participant_id and participant is None:
            raise HTTPException(404, "Participant not found in selected team")
        if data.kind == "missing_participant" and participant is None:
            raise HTTPException(422, "Select the specific participant before creating a missing-participant incident")

        if data.kind == "missing_participant":
            rows = db.execute("SELECT data FROM event_incidents").fetchall()
            for row in rows:
                existing = json.loads(row["data"])
                if (
                    existing.get("team_id") == data.team_id
                    and existing.get("participant_id") == data.participant_id
                    and existing.get("kind") == "missing_participant"
                    and existing.get("status") not in {"arrived", "resolved", "closed"}
                ):
                    existing["duplicate_reused"] = True
                    return existing

        created = now()
        incident = {
            "id": "INC-" + uuid.uuid4().hex[:10].upper(),
            **data.model_dump(),
            "team_name": team["name"],
            "participant_name": participant["name"] if participant else None,
            "status": "open",
            "created_at": created,
            "updated_at": created,
            "source": "organizer_manual",
            "timeline": [{"event": "incident_created", "at": created}],
        }
        _write_json(db, "event_incidents", incident["id"], incident)
    return incident


@router.post("/api/event/incidents/{incident_id}/dispatch")
def dispatch_incident(incident_id: str) -> dict[str, Any]:
    with connect() as db:
        # Serialize duplicate checks and inserts across threads and workers.
        db.execute("BEGIN IMMEDIATE")
        incident = _read_json(db, "event_incidents", incident_id)
        if not incident:
            raise HTTPException(404, "Incident not found")
        team = _read_json(db, "event_teams", incident["team_id"])
        if not team:
            raise HTTPException(404, "Team not found")

        rows = db.execute(
            "SELECT data FROM event_dispatches WHERE incident_id=? ORDER BY rowid DESC",
            (incident_id,),
        ).fetchall()
        existing_dispatches = [json.loads(row["data"]) for row in rows]
        current_time = datetime.now(timezone.utc)
        for previous_dispatch in existing_dispatches:
            if _expire_stale_dispatch(previous_dispatch, current_time):
                _write_json(
                    db, "event_dispatches", previous_dispatch["id"], previous_dispatch
                )

        terminal_statuses = {"arrived", "closed", "resolved", "expired"}
        active_dispatches = [
            item for item in existing_dispatches
            if item.get("status") not in terminal_statuses
        ]
        resolved_dispatches = [
            item for item in existing_dispatches
            if item.get("status") in {"arrived", "closed", "resolved"}
        ]

        if active_dispatches:
            # Preserve unresolved organizer attention before routine retries.
            priority = {
                "needs_help": 0,
                "needs_clarification": 1,
                "eta_received": 2,
                "queued": 3,
            }
            dispatch = min(
                active_dispatches,
                key=lambda item: priority.get(item.get("status"), 4),
            )
            dispatch_reused = True
        elif resolved_dispatches:
            # A completed incident stays terminal; only expired work can be retried.
            dispatch = resolved_dispatches[0]
            dispatch_reused = True
        else:
            participant = next(
                (p for p in team.get("participants", [])
                 if p.get("id") == incident.get("participant_id")),
                None,
            )
            created = now()
            dispatch = {
                "id": "DSP-" + uuid.uuid4().hex[:10].upper(),
                "incident_id": incident_id,
                "team_id": team["id"],
                "participant_id": incident.get("participant_id"),
                "participant_name": participant["name"] if participant else "Participant",
                "status": "queued",
                "attempts": 0,
                "eta_minutes": None,
                "created_at": created,
                "updated_at": created,
                "timeline": [{"event": "dispatch_queued", "at": created}],
            }
            _write_json(db, "event_dispatches", dispatch["id"], dispatch)
            existing_dispatches.append(dispatch)
            dispatch_reused = False

        incident["status"] = _incident_status(existing_dispatches)
        incident["updated_at"] = now()
        if not dispatch_reused:
            incident.setdefault("timeline", []).append({
                "event": "dispatch_queued",
                "dispatch_id": dispatch["id"],
                "at": incident["updated_at"],
            })
        _write_json(db, "event_incidents", incident_id, incident)

    return {
        "dispatch": dispatch,
        "dispatch_reused": dispatch_reused,
        "call_mode": "mock_or_manual",
        "note": "Dispatch queued only. No call or SMS is sent by this endpoint.",
    }


@router.get("/api/event/dispatches")
def list_dispatches(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, Any]]:
    rows, total = _read_page("event_dispatches", limit, offset)
    _set_page_headers(response, total, limit, offset)
    return rows


@router.post("/api/event/dispatches/{dispatch_id}/response")
def record_dispatch_response(dispatch_id: str, data: DispatchResponse) -> dict[str, Any]:
    eta = parse_eta_minutes(" ".join(part for part in (data.eta, data.message) if part))
    with connect() as db:
        # Serialize the whole read/modify/write sequence across request threads
        # and multiple server workers; no update can silently overwrite another.
        db.execute("BEGIN IMMEDIATE")
        dispatch = _read_json(db, "event_dispatches", dispatch_id)
        if not dispatch:
            raise HTTPException(404, "Dispatch not found")
        dispatch["attempts"] = int(dispatch.get("attempts", 0)) + 1
        dispatch["updated_at"] = now()
        # Arrival is terminal for this dispatch. Later duplicate or vague
        # responses remain in the timeline but cannot reopen its workflow state.
        if dispatch.get("status") != "arrived":
            if data.arrived:
                dispatch["status"] = "arrived"
            elif data.needs_help:
                dispatch["status"] = "needs_help"
            elif eta is not None:
                dispatch["status"] = "eta_received"
                dispatch["eta_minutes"] = eta
                dispatch["eta_received_at"] = dispatch["updated_at"]
            else:
                dispatch["status"] = "needs_clarification"
        dispatch.setdefault("timeline", []).append({
            "event": "participant_response",
            "message": data.message,
            "eta_minutes": eta,
            "arrived": data.arrived,
            "needs_help": data.needs_help,
            "at": now(),
        })
        _write_json(db, "event_dispatches", dispatch_id, dispatch)

        if dispatch.get("call_sid"):
            call_row = db.execute(
                "SELECT data FROM calls WHERE call_id=?", (dispatch["call_sid"],)
            ).fetchone()
            if call_row:
                call_record = json.loads(call_row["data"])
                if data.arrived:
                    call_record["status"] = "Connected"
                    call_record["voice_intent"] = "arrived"
                elif eta is not None:
                    call_record["status"] = "Waiting"
                    call_record["voice_intent"] = "late_arrival"
                    call_record["eta_minutes"] = eta
                    call_record["eta_label"] = f"{eta} min"
                elif data.needs_help:
                    call_record["status"] = "Waiting"
                    call_record["voice_intent"] = "help_request"
                call_record["last_voice_message"] = data.message
                call_record["updatedAt"] = now()
                db.execute(
                    "UPDATE calls SET data=? WHERE call_id=?",
                    (json.dumps(call_record), dispatch["call_sid"]),
                )

        incident = _read_json(db, "event_incidents", dispatch["incident_id"])
        if incident:
            if data.needs_help:
                team = _read_json(db, "event_teams", dispatch["team_id"])
                participant = next(
                    (person for person in (team or {}).get("participants", [])
                     if person.get("id") == dispatch.get("participant_id")),
                    None,
                )
                action_id = dispatch.get("participant_call_action_id")
                participant_call = _read_json(db, "actions", action_id) if action_id else None
                if not participant_call and participant:
                    created = now()
                    participant_call = {
                        "id": "ACTION-" + uuid.uuid4().hex[:12].upper(),
                        "type": "participant_call",
                        "team_id": dispatch["team_id"],
                        "team": team["name"],
                        "team_name": team["name"],
                        "participant_id": dispatch.get("participant_id"),
                        "participant_name": participant["name"],
                        "to_number": participant.get("phone"),
                        "incident_id": incident["id"],
                        "dispatch_id": dispatch["id"],
                        "description": f"Call {participant['name']} from {team['name']} after requesting help.",
                        "original_message": data.message,
                        "status": "Pending",
                        "created_at": created,
                        "updated_at": created,
                        "status_history": [{"status": "Pending", "timestamp": created}],
                        "execution": None,
                        "execution_history": [],
                    }
                    _write_json(db, "actions", participant_call["id"], participant_call)
                    dispatch["participant_call_action_id"] = participant_call["id"]
                    dispatch.setdefault("timeline", []).append({
                        "event": "participant_call_approval_requested",
                        "action_id": participant_call["id"],
                        "at": now(),
                    })
                    dispatch["updated_at"] = now()
                    _write_json(db, "event_dispatches", dispatch_id, dispatch)
                    incident.setdefault("timeline", []).append({
                        "event": "participant_call_approval_requested",
                        "dispatch_id": dispatch_id,
                        "action_id": participant_call["id"],
                        "at": now(),
                    })
            rows = db.execute(
                "SELECT data FROM event_dispatches WHERE incident_id=?",
                (incident["id"],),
            ).fetchall()
            all_dispatches = [json.loads(row["data"]) for row in rows]
            incident["status"] = _incident_status(all_dispatches)
            incident["updated_at"] = now()
            incident.setdefault("timeline", []).append({
                "event": "participant_response",
                "dispatch_id": dispatch_id,
                "status": dispatch["status"],
                "at": now(),
            })
            _write_json(db, "event_incidents", incident["id"], incident)

    return {
        "success": True,
        "dispatch": dispatch,
        "incident": incident,
        "organizer_action_required": dispatch["status"] in {
            "needs_help", "needs_clarification"
        },
    }


@router.post("/api/event/dispatches/{dispatch_id}/follow-up")
def create_lead_followup(dispatch_id: str) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        dispatch = _read_json(db, "event_dispatches", dispatch_id)
        if not dispatch:
            raise HTTPException(404, "Dispatch not found")
        team = _read_json(db, "event_teams", dispatch["team_id"])
        if not team:
            raise HTTPException(404, "Team not found")

        existing_id = dispatch.get("followup_action_id")
        existing = _read_json(db, "actions", existing_id) if existing_id else None
        if existing:
            followup = existing
        else:
            created = now()
            followup = {
                "id": "ACTION-" + uuid.uuid4().hex[:12].upper(),
                "type": "team_lead_followup",
                "team_id": team["id"],
                "team": team["name"],
                "team_name": team["name"],
                "incident_id": dispatch["incident_id"],
                "participant_id": dispatch.get("participant_id"),
                "participant_name": dispatch.get("participant_name"),
                "dispatch_id": dispatch_id,
                "description": (
                    f"Follow up with {team['lead_name']} about "
                    f"{dispatch['participant_name']}."
                ),
                "original_message": "Participant dispatch requires team-lead follow-up.",
                "room_number": None,
                "status": "Pending",
                "created_at": created,
                "updated_at": created,
                "status_history": [{"status": "Pending", "timestamp": created}],
                "execution": None,
                "execution_history": [],
            }
            _write_json(db, "actions", followup["id"], followup)
            dispatch["followup_action_id"] = followup["id"]
            dispatch.setdefault("timeline", []).append({
                "event": "team_lead_followup_requested",
                "action_id": followup["id"],
                "at": now(),
            })
            dispatch["updated_at"] = now()
            _write_json(db, "event_dispatches", dispatch_id, dispatch)
            incident = _read_json(db, "event_incidents", dispatch["incident_id"])
            if incident:
                incident.setdefault("timeline", []).append({
                    "event": "team_lead_followup_approval_requested",
                    "dispatch_id": dispatch_id,
                    "action_id": followup["id"],
                    "at": now(),
                })
                incident["updated_at"] = now()
                _write_json(db, "event_incidents", incident["id"], incident)

    return {
        "success": True,
        "organizer_action": followup,
        "note": "Approval required before any real-world contact.",
    }


@router.post("/api/event/room-changes")
def create_room_change(data: RoomChangeCreate) -> dict[str, Any]:
    if not data.old_room or not data.new_room:
        raise HTTPException(422, "Both old_room and new_room are required")
    if data.old_room.casefold() == data.new_room.casefold():
        raise HTTPException(422, "new_room must differ from old_room")

    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        teams = [
            json.loads(row["data"])
            for row in db.execute("SELECT data FROM event_teams").fetchall()
        ]
        selected = None if data.affected_team_ids is None else set(data.affected_team_ids)
        affected = [
            team for team in teams
            if str(team.get("room") or "").strip().casefold() == data.old_room.casefold()
            and (selected is None or team["id"] in selected)
        ]
        if selected is not None and len(affected) != len(selected):
            raise HTTPException(422, "Every selected team must currently be assigned to the old room")
        affected.sort(key=lambda team: team.get("id", ""))

        if len(affected) > 1:
            raise HTTPException(422, "Move one team per room change so room assignments remain exclusive")

        room_inventory_enabled = False
        try:
            room_rows = db.execute(
                "SELECT room_number,data FROM event_setup_rooms"
            ).fetchall()
            room_inventory_enabled = bool(room_rows)
        except sqlite3.OperationalError:
            room_rows = []

        if not affected and room_inventory_enabled:
            raise HTTPException(404, "No team is currently assigned to the old room")
        team = affected[0] if affected else None
        destination_row = None
        destination = None

        if room_inventory_enabled and team:
            destination_row = next(
                (row for row in room_rows if str(row["room_number"]).casefold() == data.new_room.casefold()),
                None,
            )
            if destination_row is None:
                raise HTTPException(404, "Destination room is not in the event room inventory")
            destination = json.loads(destination_row["data"])
            if destination.get("status") != "available" or destination.get("team_id"):
                raise HTTPException(409, "Destination room is already assigned or reserved")

            pending_rows = db.execute(
                "SELECT data FROM event_room_changes"
            ).fetchall()
            for pending_row in pending_rows:
                pending = json.loads(pending_row["data"])
                if pending.get("status") != "in_progress":
                    continue
                pending_team_ids = {item.get("team_id") for item in pending.get("dispatches", [])}
                if data.new_room.casefold() == str(pending.get("new_room", "")).casefold():
                    raise HTTPException(409, "Destination room is reserved by another pending room change")
                if team["id"] in pending_team_ids:
                    raise HTTPException(409, "This team already has a pending room change")

        created = now()
        change_id = "ROOM-" + uuid.uuid4().hex[:10].upper()
        dispatches = []
        if team:
            dispatches.append({
                "id": "RND-" + uuid.uuid4().hex[:10].upper(),
                "team_id": team["id"],
                "team_name": team["name"],
                "presentation_at": team.get("presentation_at"),
                "message": (
                    f"{team['name']}: your room has changed from "
                    f"{data.old_room} to {data.new_room}."
                ),
                "status": "pending",
                "notification_attempts": [],
                "created_at": created,
            })
        change = {
            "id": change_id,
            "old_room": data.old_room,
            "new_room": data.new_room,
            "reason": data.reason,
            "status": "in_progress" if dispatches else "completed",
            "created_at": created,
            "total_teams": len(dispatches),
            "acknowledged": 0,
            "room_inventory_enabled": room_inventory_enabled,
            "dispatches": dispatches,
            "timeline": [{"event": "room_change_created", "at": created}],
        }
        if room_inventory_enabled and team and destination is not None and destination_row is not None:
            destination["status"] = "reserved"
            destination["pending_change_id"] = change_id
            destination["pending_team_id"] = team["id"]
            db.execute(
                "UPDATE event_setup_rooms SET data=? WHERE room_number=?",
                (json.dumps(destination), destination_row["room_number"]),
            )
        _write_json(db, "event_room_changes", change_id, change)
    return change


@router.get("/api/event/room-changes")
def list_room_changes(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, Any]]:
    rows, total = _read_page("event_room_changes", limit, offset)
    _set_page_headers(response, total, limit, offset)
    return rows


@router.post("/api/event/room-changes/{change_id}/ack/{dispatch_id}")
def acknowledge_room_change(
    change_id: str,
    dispatch_id: str,
    data: AcknowledgeRequest,
) -> dict[str, Any]:
    actor = "organizer"
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        change = _read_json(db, "event_room_changes", change_id)
        if not change:
            raise HTTPException(404, "Room change not found")
        item = next(
            (entry for entry in change["dispatches"] if entry["id"] == dispatch_id),
            None,
        )
        if not item:
            raise HTTPException(404, "Team notification not found")

        if item["status"] != "acknowledged":
            # Acknowledge and apply the room move in the same transaction.
            # The old-room and reservation checks prevent stale acknowledgements
            # from duplicating or overwriting a later assignment.
            team = _read_json(db, "event_teams", item["team_id"])
            if not team or str(team.get("room", "")).casefold() != change["old_room"].casefold():
                raise HTTPException(409, "Team room changed after this notification was created")

            if change.get("room_inventory_enabled"):
                destination_row = db.execute(
                    "SELECT data FROM event_setup_rooms WHERE room_number=?",
                    (change["new_room"],),
                ).fetchone()
                if destination_row is None:
                    raise HTTPException(409, "Reserved destination room is no longer available")
                destination = json.loads(destination_row["data"])
                if (
                    destination.get("status") != "reserved"
                    or destination.get("pending_change_id") != change_id
                    or destination.get("pending_team_id") != team["id"]
                ):
                    raise HTTPException(409, "Destination room reservation is no longer valid")

                old_row = db.execute(
                    "SELECT data FROM event_setup_rooms WHERE room_number=?",
                    (change["old_room"],),
                ).fetchone()
                if old_row is not None:
                    old_data = json.loads(old_row["data"])
                    old_data.update({"status": "available", "team_id": None})
                    old_data.pop("pending_change_id", None)
                    old_data.pop("pending_team_id", None)
                    db.execute(
                        "UPDATE event_setup_rooms SET data=? WHERE room_number=?",
                        (json.dumps(old_data), change["old_room"]),
                    )

                destination.update({"status": "assigned", "team_id": team["id"]})
                destination.pop("pending_change_id", None)
                destination.pop("pending_team_id", None)
                db.execute(
                    "UPDATE event_setup_rooms SET data=? WHERE room_number=?",
                    (json.dumps(destination), change["new_room"]),
                )

            team["room"] = change["new_room"]
            team["updated_at"] = now()
            _write_json(db, "event_teams", team["id"], team)

            item["status"] = "acknowledged"
            item["acknowledged_by"] = actor
            item["acknowledged_at"] = now()
            change["acknowledged"] = sum(
                entry["status"] == "acknowledged" for entry in change["dispatches"]
            )
            change["status"] = (
                "completed"
                if change["acknowledged"] == change["total_teams"]
                else "in_progress"
            )
            change.setdefault("timeline", []).append({
                "event": "room_change_acknowledged",
                "dispatch_id": dispatch_id,
                "team_id": team["id"],
                "at": item["acknowledged_at"],
            })
            if change["status"] == "completed":
                change["completed_at"] = item["acknowledged_at"]
                change["timeline"].append({
                    "event": "room_change_completed",
                    "team_id": team["id"],
                    "at": item["acknowledged_at"],
                })
            _write_json(db, "event_room_changes", change_id, change)

    return change


@router.post("/api/event/room-changes/{change_id}/cancel")
def cancel_room_change(change_id: str) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        change = _read_json(db, "event_room_changes", change_id)
        if not change:
            raise HTTPException(404, "Room change not found")
        if change.get("status") == "completed":
            raise HTTPException(409, "A completed room change cannot be cancelled")
        if change.get("status") == "cancelled":
            return change
        if any(item.get("status") == "acknowledged" for item in change.get("dispatches", [])):
            raise HTTPException(409, "A room change with an acknowledged move cannot be cancelled")

        if change.get("room_inventory_enabled"):
            destination_row = db.execute(
                "SELECT data FROM event_setup_rooms WHERE room_number=?",
                (change["new_room"],),
            ).fetchone()
            if destination_row is not None:
                destination = json.loads(destination_row["data"])
                if destination.get("pending_change_id") == change_id:
                    destination.update({"status": "available", "team_id": None})
                    destination.pop("pending_change_id", None)
                    destination.pop("pending_team_id", None)
                    db.execute(
                        "UPDATE event_setup_rooms SET data=? WHERE room_number=?",
                        (json.dumps(destination), change["new_room"]),
                    )

        cancelled_at = now()
        for item in change.get("dispatches", []):
            if item.get("status") not in {"acknowledged", "unreachable"}:
                item["status"] = "cancelled"
                item["cancelled_at"] = cancelled_at
                item.pop("next_attempt_at", None)
        change["status"] = "cancelled"
        change["cancelled_at"] = cancelled_at
        change.setdefault("timeline", []).append({
            "event": "room_change_cancelled",
            "at": cancelled_at,
        })
        _write_json(db, "event_room_changes", change_id, change)
    return change


@router.post("/api/event/room-changes/{change_id}/notify/{dispatch_id}/attempt")
def attempt_room_notification(
    change_id: str,
    dispatch_id: str,
    data: RoomNotificationAttempt,
) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        change = _read_json(db, "event_room_changes", change_id)
        if not change:
            raise HTTPException(404, "Room change not found")
        item = next(
            (entry for entry in change["dispatches"] if entry["id"] == dispatch_id),
            None,
        )
        if not item:
            raise HTTPException(404, "Team notification not found")
        if item.get("status") in {"acknowledged", "unreachable"}:
            return {
                "success": True,
                "dispatch": item,
                "change": change,
                "next_recipient": None,
                "note": "Notification workflow is already terminal; no additional attempt was recorded.",
            }
        next_attempt_at = _parse_timestamp(item.get("next_attempt_at"))
        current_time = datetime.now(timezone.utc)
        if not data.force and next_attempt_at is not None and next_attempt_at > current_time:
            return {
                "success": True,
                "dispatch": item,
                "change": change,
                "next_recipient": None,
                "note": "The next simulated notification attempt is not due yet.",
            }

        team = _read_json(db, "event_teams", item["team_id"])
        if not team:
            raise HTTPException(404, "Team not found")
        participants = team.get("participants", [])
        lead_name = str(team.get("lead_name") or team["name"])
        other_members = [
            person for person in participants
            if str(person.get("name", "")).strip().casefold() != lead_name.strip().casefold()
        ]
        attempts = item.setdefault("notification_attempts", [])
        attempt_number = len(attempts) + 1
        if attempt_number <= 2:
            recipient_type = "team_lead"
            recipient_name = lead_name
        else:
            member_index = attempt_number - 3
            if member_index >= len(other_members):
                item["status"] = "unreachable"
                item["unreachable_at"] = now()
                change.setdefault("timeline", []).append({
                    "event": "room_notification_exhausted",
                    "dispatch_id": dispatch_id,
                    "at": item["unreachable_at"],
                })
                _write_json(db, "event_room_changes", change_id, change)
                return {
                    "success": True,
                    "dispatch": item,
                    "change": change,
                    "next_recipient": None,
                    "note": "No response from the team lead or available team members.",
                }
            recipient_type = "team_member"
            recipient_name = other_members[member_index]["name"]

        attempted_at = now()
        attempt = {
            "attempt": attempt_number,
            "recipient_type": recipient_type,
            "recipient_name": recipient_name,
            "outcome": data.outcome,
            "mode": "simulation",
            "at": attempted_at,
        }
        attempts.append(attempt)
        item["updated_at"] = attempted_at
        change.setdefault("timeline", []).append({
            "event": "room_notification_attempt",
            "dispatch_id": dispatch_id,
            **attempt,
        })

        if data.outcome == "acknowledged":
            if str(team.get("room", "")).casefold() != change["old_room"].casefold():
                raise HTTPException(409, "Team room changed after this notification was created")
            if change.get("room_inventory_enabled"):
                destination_row = db.execute(
                    "SELECT data FROM event_setup_rooms WHERE room_number=?",
                    (change["new_room"],),
                ).fetchone()
                if destination_row is None:
                    raise HTTPException(409, "Reserved destination room is no longer available")
                destination = json.loads(destination_row["data"])
                if (
                    destination.get("status") != "reserved"
                    or destination.get("pending_change_id") != change_id
                    or destination.get("pending_team_id") != team["id"]
                ):
                    raise HTTPException(409, "Destination room reservation is no longer valid")
                old_row = db.execute(
                    "SELECT data FROM event_setup_rooms WHERE room_number=?",
                    (change["old_room"],),
                ).fetchone()
                if old_row is not None:
                    old_data = json.loads(old_row["data"])
                    old_data.update({"status": "available", "team_id": None})
                    old_data.pop("pending_change_id", None)
                    old_data.pop("pending_team_id", None)
                    db.execute(
                        "UPDATE event_setup_rooms SET data=? WHERE room_number=?",
                        (json.dumps(old_data), change["old_room"]),
                    )
                destination.update({"status": "assigned", "team_id": team["id"]})
                destination.pop("pending_change_id", None)
                destination.pop("pending_team_id", None)
                db.execute(
                    "UPDATE event_setup_rooms SET data=? WHERE room_number=?",
                    (json.dumps(destination), change["new_room"]),
                )
            team["room"] = change["new_room"]
            team["updated_at"] = attempted_at
            _write_json(db, "event_teams", team["id"], team)
            item["status"] = "acknowledged"
            item["acknowledged_by"] = recipient_name
            item["acknowledged_at"] = attempted_at
            item.pop("next_attempt_at", None)
            change["acknowledged"] = sum(
                entry["status"] == "acknowledged" for entry in change["dispatches"]
            )
            change["status"] = (
                "completed"
                if change["acknowledged"] == change["total_teams"]
                else "in_progress"
            )
            if change["status"] == "completed":
                change["completed_at"] = attempted_at
                change["timeline"].append({
                    "event": "room_change_completed",
                    "team_id": team["id"],
                    "at": attempted_at,
                })
            next_recipient = None
        else:
            maximum_attempts = 2 + len(other_members)
            if attempt_number >= maximum_attempts:
                item["status"] = "unreachable"
                item["unreachable_at"] = attempted_at
                item.pop("next_attempt_at", None)
                next_recipient = None
            else:
                item["status"] = "pending"
                item["next_attempt_at"] = (
                    datetime.now(timezone.utc) + timedelta(minutes=15)
                ).isoformat()
                next_recipient = (
                    {"type": "team_lead", "name": lead_name}
                    if attempt_number == 1
                    else {"type": "team_member", "name": other_members[0]["name"]}
                    if attempt_number == 2 and other_members
                    else {"type": "team_member", "name": other_members[attempt_number - 2]["name"]}
                )
        _write_json(db, "event_room_changes", change_id, change)

    return {
        "success": True,
        "dispatch": item,
        "change": change,
        "next_recipient": next_recipient,
        "note": "Simulated notification only. No phone call or SMS was sent.",
    }


@router.get("/api/event/summary")
def event_summary() -> dict[str, Any]:
    incidents = all_rows("event_incidents")
    dispatches = all_rows("event_dispatches")
    changes = all_rows("event_room_changes")
    teams = all_rows("event_teams")
    participants = [
        participant
        for team in teams
        for participant in team.get("participants", [])
    ]
    judges: list[dict[str, Any]] = []
    hospitality: list[dict[str, Any]] = []
    with connect() as db:
        try:
            judges = [
                json.loads(row["data"])
                for row in db.execute("SELECT data FROM event_setup_judges").fetchall()
            ]
        except sqlite3.OperationalError:
            pass
        try:
            hospitality = [
                json.loads(row["data"])
                for row in db.execute("SELECT data FROM event_hospitality_requests").fetchall()
            ]
        except sqlite3.OperationalError:
            pass
    return {
        "teams": len(teams),
        "participants_present": sum(person.get("status") == "present" for person in participants),
        "participants_absent": sum(person.get("status") == "absent" for person in participants),
        "participants_unchecked": sum(person.get("status", "unchecked") == "unchecked" for person in participants),
        "judges_present": sum(judge.get("check_in_status") == "present" for judge in judges),
        "judges_absent": sum(judge.get("check_in_status") == "absent" for judge in judges),
        "judges_unchecked": sum(judge.get("check_in_status", "unchecked") == "unchecked" for judge in judges),
        "hospitality_pending": sum(item.get("status") == "pending" for item in hospitality),
        "hospitality_approved": sum(item.get("status") == "approved" for item in hospitality),
        "open_incidents": sum(
            incident.get("status") not in {"arrived", "resolved", "closed"}
            for incident in incidents
        ),
        "active_dispatches": sum(
            dispatch.get("status") not in {"arrived", "closed"}
            for dispatch in dispatches
        ),
        "room_changes": len(changes),
        "room_changes_pending": sum(change.get("status") == "in_progress" for change in changes),
        "room_notifications_acknowledged": sum(
            change["acknowledged"] for change in changes
        ),
        "room_notifications_total": sum(
            change["total_teams"] for change in changes
        ),
    }
