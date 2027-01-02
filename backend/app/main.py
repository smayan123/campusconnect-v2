from datetime import datetime, timezone
from contextlib import asynccontextmanager, contextmanager
from collections import deque
from contextvars import ContextVar
import anyio
import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from twilio.request_validator import RequestValidator

from app import auth
from app.auth import AuthenticatedSession, require_authenticated_session
from app.ai.agent import process_participant_response
from app.ai.voice_handler import (
    build_voice_greeting,
    process_voice_response,
    process_eta_response,
)
from app import event_intelligence, event_setup, team_checkin, event_watcher, twilio_service
from app.twilio_service import start_outbound_call

MOCK_CALLS = twilio_service.MOCK_CALLS

event_intelligence_router = event_intelligence.router


def find_voice_outcome_by_idempotency_key(idempotency_key: str) -> dict | None:
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT data FROM voice_outcomes ORDER BY id DESC"
        ).fetchall()
    for row in rows:
        outcome = json.loads(row["data"])
        if outcome.get("idempotency_key") == idempotency_key:
            return outcome
    return None


_request_id_context: ContextVar[str] = ContextVar("request_id", default="-")
_call_sid_context: ContextVar[str] = ContextVar("call_sid", default="-")
_action_id_context: ContextVar[str] = ContextVar("action_id", default="-")


class RequestContextFilter(logging.Filter):
    """Attach request and workflow identifiers to every application log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = getattr(record, "request_id", _request_id_context.get())
        record.call_sid = getattr(record, "call_sid", _call_sid_context.get())
        record.action_id = getattr(record, "action_id", _action_id_context.get())
        return True


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format=(
        "%(asctime)s %(levelname)s request_id=%(request_id)s "
        "call_sid=%(call_sid)s action_id=%(action_id)s "
        "%(name)s: %(message)s"
    ),
)
logger = logging.getLogger("campusconnect")
logger.addFilter(RequestContextFilter())


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Initialize persisted schemas at application startup, not module import.
    initialize_database()
    auth.init_db()
    event_intelligence.init_db()
    event_setup.init_db()
    watcher_task = asyncio.create_task(event_watcher.run())
    try:
        yield
    finally:
        watcher_task.cancel()
        try:
            await watcher_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="CampusConnect API",
    description="Backend API for CampusConnect event operations",
    version="1.2.0",
    lifespan=lifespan,
)

app.include_router(event_intelligence_router)
app.include_router(event_setup.router)
app.include_router(event_setup.public_router)
app.include_router(team_checkin.admin_router)
app.include_router(team_checkin.public_router)
app.include_router(auth.router)

def configured_cors_origins() -> list[str]:
    return auth.configured_origins()


app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Request-ID", "X-Total-Count", "X-Limit", "X-Offset",
        "X-RateLimit-Limit", "X-RateLimit-Remaining", "Retry-After",
    ],
    max_age=600,
)

# The demo dashboard polls five Event Intelligence reads every eight seconds
# (about 38 requests/minute). The default allows normal use while bounding
# accidental loops. This in-memory limiter is per worker; multi-worker
# deployments should move the counter to Redis or an API gateway.
_EVENT_RATE_LIMITS: dict[str, deque[float]] = {}
_EVENT_RATE_LIMIT_LOCK = threading.Lock()


def _positive_setting(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return value if value > 0 else default
    except (TypeError, ValueError):
        return default


@app.middleware("http")
async def request_context_and_event_rate_limit(request: Request, call_next):
    supplied_id = request.headers.get("X-Request-ID", "").strip()
    request_id = (
        supplied_id
        if supplied_id and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", supplied_id)
        else uuid.uuid4().hex
    )
    request_token = _request_id_context.set(request_id)
    try:
        if request.method != "OPTIONS" and request.url.path.startswith("/api/event/"):
            client_host = request.client.host if request.client else "unknown"
            now_monotonic = time.monotonic()
            window_seconds = _positive_setting("EVENT_API_RATE_WINDOW_SECONDS", 60)
            limit = _positive_setting("EVENT_API_RATE_LIMIT_PER_MINUTE", 120)
            retry_after = None
            remaining = 0
            with _EVENT_RATE_LIMIT_LOCK:
                requests = _EVENT_RATE_LIMITS.setdefault(client_host, deque())
                while requests and requests[0] <= now_monotonic - window_seconds:
                    requests.popleft()
                if len(requests) >= limit:
                    retry_after = max(1, int(requests[0] + window_seconds - now_monotonic + 0.999))
                else:
                    requests.append(now_monotonic)
                    remaining = max(0, limit - len(requests))
                if len(_EVENT_RATE_LIMITS) > 4096:
                    oldest_key = next(iter(_EVENT_RATE_LIMITS))
                    if oldest_key != client_host:
                        _EVENT_RATE_LIMITS.pop(oldest_key, None)

            if retry_after is not None:
                logger.warning(
                    "Event API rate limit exceeded client=%s path=%s",
                    client_host,
                    request.url.path,
                )
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many Event Intelligence requests. Retry shortly."},
                    headers={
                        "Retry-After": str(retry_after),
                        "X-Request-ID": request_id,
                        "X-RateLimit-Limit": str(limit),
                        "X-RateLimit-Remaining": "0",
                    },
                )

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        if request.method != "OPTIONS" and request.url.path.startswith("/api/event/"):
            response.headers["X-RateLimit-Limit"] = str(
                _positive_setting("EVENT_API_RATE_LIMIT_PER_MINUTE", 120)
            )
            response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
    except Exception:
        logger.exception("Unhandled request exception method=%s path=%s", request.method, request.url.path)
        raise
    finally:
        _request_id_context.reset(request_token)


class ParticipantMessage(BaseModel):
    message: str


class OutboundCallRequest(BaseModel):
    to_number: str
    participant_name: str = "Participant"


class ActionExecuteRequest(BaseModel):
    to_number: str | None = None
    participant_name: str = "Participant"
    confirm_real_call: bool = False


class CallModeUpdate(BaseModel):
    mode: Literal["mock", "live"]
    confirm_live_mode: bool = False


class ActionStatusUpdate(BaseModel):
    status: Literal[
        "Approved",
        "Rejected",
        "Executing",
        "Completed",
        "Failed",
        "Pending",
    ]


class RoomChangeCreate(BaseModel):
    team: str
    current: str
    requested: str
    status: Literal[
        "Pending approval",
        "Approved",
        "Notification sent",
        "Completed",
    ] = "Pending approval"


class RoomChangeUpdate(BaseModel):
    status: Literal[
        "Pending approval",
        "Approved",
        "Notification sent",
        "Completed",
    ]


# SQLite is the source of truth. This lock only coordinates threads in this
# process; BEGIN IMMEDIATE protects shared writes across worker processes.
ACTIONS_LOCK = threading.RLock()

# Action simulations should finish quickly. A five-minute lease leaves room for
# scheduling pauses while avoiding recovery of another live worker's action.
ACTION_EXECUTION_LEASE_SECONDS = 300

# SQLite database is stored beside this file:
# backend/app/campusconnect.db
DATABASE_PATH = Path(os.getenv("CAMPUSCONNECT_DB_PATH", str(Path(__file__).resolve().parent / "campusconnect.db")))


@contextmanager
def get_db_connection():
    connection = None
    try:
        DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            DATABASE_PATH, timeout=30, isolation_level="DEFERRED"
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=30000")
        yield connection
        connection.commit()
    except Exception as error:
        if isinstance(error, HTTPException):
            logger.warning(
                "SQLite transaction aborted by HTTP error status=%s",
                error.status_code,
            )
        else:
            logger.exception("SQLite connection or transaction failed")
        if connection is not None:
            try:
                connection.rollback()
            except sqlite3.Error:
                logger.exception("SQLite rollback failed")
        raise
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                logger.exception("SQLite connection close failed")


def _recover_action_if_stale(
    connection: sqlite3.Connection,
    action: dict,
    *,
    current_time: datetime | None = None,
) -> dict:
    """Recover only expired execution leases, not actions owned by live workers."""
    if action.get("status") != "Executing":
        return action

    now_value = current_time or datetime.now(timezone.utc)
    started_value = action.get("execution_started_at")
    try:
        if not started_value:
            raise ValueError("Missing execution start time")
        started_at = datetime.fromisoformat(str(started_value).replace("Z", "+00:00"))
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        is_stale = (
            now_value - started_at
        ).total_seconds() >= ACTION_EXECUTION_LEASE_SECONDS
    except (TypeError, ValueError, OverflowError):
        # Rows without a usable lease timestamp cannot safely remain Executing.
        is_stale = True

    if not is_stale:
        return action

    recovered_at = now_value.isoformat()
    interrupted = {
        "mode": "simulation",
        "status": "interrupted",
        "success": False,
        "message": (
            "Execution was interrupted by a server restart or expired worker lease. "
            "Re-approve before retrying."
        ),
        "started_at": action.get("execution_started_at"),
        "completed_at": recovered_at,
        "real_world_action_performed": False,
    }
    action["status"] = "Failed"
    action["execution"] = interrupted
    action.setdefault("execution_history", []).append(interrupted)
    action.setdefault("status_history", []).append({
        "status": "Failed",
        "timestamp": recovered_at,
    })
    action["updated_at"] = recovered_at
    action.pop("execution_started_at", None)
    action.pop("execution_token", None)
    connection.execute(
        "UPDATE actions SET data=? WHERE action_id=?",
        (json.dumps(action), action["id"]),
    )
    return action


def initialize_database():
    with get_db_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS actions (
                action_id TEXT PRIMARY KEY,
                data TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS voice_outcomes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS calls (
                call_id TEXT PRIMARY KEY,
                data TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS incidents (
                incident_id TEXT PRIMARY KEY,
                data TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS room_changes (
                room_change_id TEXT PRIMARY KEY,
                data TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS voice_sessions (
                call_sid TEXT PRIMARY KEY,
                data TEXT NOT NULL
            )
            """
        )

        # Serialize recovery with action claims. A newly starting worker must
        # not mark another worker's recent execution as interrupted.
        connection.execute("BEGIN IMMEDIATE")
        action_rows = connection.execute(
            "SELECT data FROM actions ORDER BY rowid"
        ).fetchall()
        for row in action_rows:
            _recover_action_if_stale(connection, json.loads(row["data"]))




def save_call(call: dict):
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO calls (call_id, data)
            VALUES (?, ?)
            ON CONFLICT(call_id) DO UPDATE SET data = excluded.data
            """,
            (call["id"], json.dumps(call)),
        )


def save_action(action: dict):
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO actions (action_id, data)
            VALUES (?, ?)
            ON CONFLICT(action_id) DO UPDATE SET data = excluded.data
            """,
            (action["id"], json.dumps(action)),
        )


def save_voice_outcome(outcome: dict):
    with get_db_connection() as connection:
        connection.execute(
            "INSERT INTO voice_outcomes (data) VALUES (?)",
            (json.dumps(outcome),),
        )


def save_incident(incident: dict):
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO incidents (incident_id, data)
            VALUES (?, ?)
            ON CONFLICT(incident_id) DO UPDATE SET data = excluded.data
            """,
            (incident["id"], json.dumps(incident)),
        )


def get_incident_records():
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT data FROM incidents ORDER BY rowid DESC"
        ).fetchall()
    return [json.loads(row["data"]) for row in rows]


_PAGE_TABLES = {
    "calls": ("calls", "rowid DESC"),
    "actions": ("actions", "rowid DESC"),
    "incidents": ("incidents", "rowid DESC"),
    "room_changes": ("room_changes", "rowid DESC"),
    "voice_outcomes": ("voice_outcomes", "id ASC"),
    "voice_sessions": ("voice_sessions", "rowid DESC"),
}


def _read_json_page(
    table: str, limit: int, offset: int
) -> tuple[list[dict], int]:
    """Read a bounded page while retaining the existing array response contract."""
    if table not in _PAGE_TABLES:
        raise ValueError("Unsupported paginated table")
    table_name, ordering = _PAGE_TABLES[table]
    with get_db_connection() as connection:
        total = connection.execute(
            f"SELECT COUNT(*) AS total FROM {table_name}"
        ).fetchone()["total"]
        rows = connection.execute(
            f"SELECT data FROM {table_name} ORDER BY {ordering} LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [json.loads(row["data"]) for row in rows], int(total)


def _set_pagination_headers(
    response: Response | None, total: int, limit: int, offset: int
) -> None:
    # HTTP requests receive pagination metadata; direct service/test calls
    # may omit FastAPI's injected Response object.
    if response is None:
        return
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Limit"] = str(limit)
    response.headers["X-Offset"] = str(offset)


def save_room_change(room_change: dict):
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO room_changes (room_change_id, data)
            VALUES (?, ?)
            ON CONFLICT(room_change_id) DO UPDATE SET data = excluded.data
            """,
            (room_change["id"], json.dumps(room_change)),
        )


def get_room_change_records():
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT data FROM room_changes ORDER BY rowid DESC"
        ).fetchall()
    return [json.loads(row["data"]) for row in rows]



def get_voice_session(call_sid: str):
    if not call_sid:
        return None
    with get_db_connection() as connection:
        row = connection.execute(
            "SELECT data FROM voice_sessions WHERE call_sid = ?",
            (call_sid,),
        ).fetchone()
    return json.loads(row["data"]) if row else None


def save_voice_session(call_sid: str, session: dict):
    if not call_sid:
        return
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO voice_sessions (call_sid, data) VALUES (?, ?)
            ON CONFLICT(call_sid) DO UPDATE SET data = excluded.data
            """,
            (call_sid, json.dumps(session)),
        )


def find_call_by_sid(call_sid: str):
    if not call_sid:
        return None
    with get_db_connection() as connection:
        row = connection.execute(
            "SELECT data FROM calls WHERE call_id = ?",
            (call_sid,),
        ).fetchone()
    return json.loads(row["data"]) if row else None


def update_call_from_voice(call_sid: str, analysis: dict):
    """Persist the latest participant outcome onto its original call record."""
    if not call_sid:
        return None
    call = find_call_by_sid(call_sid)
    if not call:
        return None

    intent = analysis.get("intent")
    status_by_intent = {
        "arrived": "Connected",
        "late_arrival": "Waiting",
        "not_attending": "Queued",
        "help_request": "Waiting",
    }
    if intent in status_by_intent:
        call["status"] = status_by_intent[intent]
    call["voice_intent"] = intent
    call["last_voice_message"] = analysis.get("original_message")
    if analysis.get("eta_minutes") is not None:
        call["eta_minutes"] = analysis["eta_minutes"]
        call["eta_label"] = f"{analysis['eta_minutes']} min"
    call["updatedAt"] = utc_now()
    save_call(call)

    return call


def _build_action_record(
    action_type: str,
    description: str,
    original_message: str,
    room_number: str | None = None,
) -> dict:
    """Build a new pending action without persisting it."""
    created_at = utc_now()
    return {
        "id": f"ACTION-{uuid.uuid4().hex[:12].upper()}",
        "type": action_type,
        "description": description,
        "original_message": original_message,
        "room_number": room_number,
        "status": "Pending",
        "created_at": created_at,
        "updated_at": created_at,
        "status_history": [{"status": "Pending", "timestamp": created_at}],
        "execution": None,
        "execution_history": [],
    }


def _find_late_arrival_action_in_db(
    connection: sqlite3.Connection,
    call_sid: str,
) -> dict | None:
    """Find the one persisted ETA action for a Twilio call."""
    rows = connection.execute("SELECT data FROM actions ORDER BY rowid DESC").fetchall()
    for row in rows:
        action = json.loads(row["data"])
        if (
            action.get("type") == "late_arrival_update"
            and action.get("call_sid") == call_sid
        ):
            return action
    return None


def create_late_arrival_dispatch(analysis: dict):
    """Create or update one persistent organizer action per Twilio call.

    The database transaction is the cross-worker idempotency guard. The
    in-process lock only protects this worker's in-memory action cache.
    """
    call_sid = analysis.get("call_sid")
    eta = analysis.get("eta_minutes")
    if eta is None or not call_sid:
        return None

    participant = analysis.get("participant_name") or "Participant"
    team = analysis.get("team") or "their team"
    description = (
        f"{participant} from {team} expects to arrive in {eta} minutes. "
        "Organizer dispatch update required."
    )
    original_message = (
        analysis.get("original_message")
        or analysis.get("previous_message")
        or analysis.get("eta_message", "")
    )

    with ACTIONS_LOCK:
        with get_db_connection() as connection:
            # SQLite serializes this claim across independent Uvicorn workers,
            # not just threads sharing this process's RLock.
            connection.execute("BEGIN IMMEDIATE")
            action = _find_late_arrival_action_in_db(connection, call_sid)
            updated_at = utc_now()
            if action is None:
                action = _build_action_record(
                    action_type="late_arrival_update",
                    description=description,
                    original_message=original_message,
                )
                action.update({
                    "call_sid": call_sid,
                    "participant_name": participant,
                    "team": team,
                    "eta_minutes": eta,
                })
            else:
                action.update({
                    "eta_minutes": eta,
                    "description": description,
                    "updated_at": updated_at,
                })
            _store_action_in_db(connection, action)

    return action

def next_incident_id():
    highest_number = 0
    for incident in get_incident_records():
        try:
            number = int(incident["id"].split("-")[-1])
            highest_number = max(highest_number, number)
        except (KeyError, ValueError, AttributeError):
            continue
    return f"INC-{highest_number + 1:03d}"


def next_room_change_id():
    highest_number = 0
    for item in get_room_change_records():
        try:
            number = int(item["id"].split("-")[-1])
            highest_number = max(highest_number, number)
        except (KeyError, ValueError, AttributeError):
            continue
    return f"ROOM-{highest_number + 1:03d}"


# Database creation is managed by the application lifespan above.


ALLOWED_TRANSITIONS = {
    "Pending": ["Approved", "Rejected"],
    "Approved": ["Rejected"],
    "Executing": ["Completed", "Failed"],
    "Failed": ["Pending"],
    "Completed": [],
    "Rejected": [],
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def create_incident_from_action(action: dict):
    """Create a persisted dashboard incident from an actionable participant report."""
    action_type = action.get("type")
    if action_type not in {"help_incident", "organizer_review"}:
        return None

    existing = get_incident_records()
    incident = {
        "id": next_incident_id(),
        "type": (
            "Participant assistance"
            if action_type == "help_incident"
            else "Participant attendance review"
        ),
        "team": "Unassigned",
        "priority": "High" if action_type == "help_incident" else "Medium",
        "status": "Detected",
        "action": action.get("description", "Organizer review required."),
        "timeline": [
            "Participant response received",
            f"Action {action.get('id')} created",
        ],
        "action_id": action.get("id"),
        "created_at": utc_now(),
        "updated_at": utc_now(),
    }
    save_incident(incident)
    return incident


def create_action(
    action_type: str,
    description: str,
    original_message: str,
    room_number: str | None = None,
):
    action = _build_action_record(
        action_type=action_type,
        description=description,
        original_message=original_message,
        room_number=room_number,
    )

    # Keep the in-memory cache mutation in the same critical section as
    # persistence so GET /api/actions cannot replace the cache with a stale
    # snapshot while an action is being created.
    with ACTIONS_LOCK:
        save_action(action)

    if action_type in {"help_incident", "organizer_review"}:
        create_incident_from_action(action)

    return action

def generate_actions(result: dict, *, include_eta_action: bool = True) -> list:
    generated_actions = []

    message = result.get("original_message", "")
    intent = result.get("intent", "unknown")
    room_number = result.get("room_number")

    if result.get("notify_team"):
        action = create_action(
            action_type="team_notification",
            description=(
                "Participant requested that their team be informed. "
                "Team notification is pending."
            ),
            original_message=message,
            room_number=room_number,
        )
        generated_actions.append(action)

    if result.get("needs_help"):
        if room_number:
            description = (
                f"Participant needs help finding Room {room_number}."
            )
        else:
            description = (
                "Participant requested assistance from event organizers."
            )

        action = create_action(
            action_type="help_incident",
            description=description,
            original_message=message,
            room_number=room_number,
        )
        generated_actions.append(action)

    if intent == "not_attending":
        action = create_action(
            action_type="organizer_review",
            description=(
                "Participant reported that they cannot attend. "
                "Organizer review is required."
            ),
            original_message=message,
        )
        generated_actions.append(action)

    if result.get("needs_review"):
        action = create_action(
            action_type="organizer_review",
            description=(
                "Participant response could not be confidently classified. "
                "Organizer review is required."
            ),
            original_message=message,
        )
        generated_actions.append(action)

    # The text-based participant response tester also creates a persistent
    # dispatch update when a concrete future ETA is available. The Twilio
    # callback opts out here because it uses the call-SID idempotent updater.
    eta_minutes = result.get("eta_minutes")
    if include_eta_action and eta_minutes is not None:
        participant = result.get("participant_name", "Participant")
        team = result.get("team", "their team")
        action = create_action(
            action_type="late_arrival_update",
            description=(
                f"{participant} from {team} expects to arrive in "
                f"{eta_minutes} minutes. Organizer dispatch update required."
            ),
            original_message=message,
        )
        action.update({
            "participant_name": participant,
            "team": team,
            "eta_minutes": eta_minutes,
        })
        save_action(action)
        generated_actions.append(action)

    return generated_actions


@app.get("/")
def home():
    return {"message": "CampusConnect API is running"}


@app.get("/health")
def health():
    return {"status": "healthy"}


def _live_calls_allowed() -> bool:
    return os.getenv("ALLOW_REAL_CALLS", "false").strip().lower() in {"1", "true", "yes", "on"}


@app.get("/api/settings/call-mode")
def get_call_mode(_: AuthenticatedSession = Depends(require_authenticated_session)):
    return {"mode": "mock" if MOCK_CALLS else "live", "mock_calls": MOCK_CALLS, "live_calls_allowed": _live_calls_allowed()}


@app.post("/api/settings/call-mode")
def update_call_mode(data: CallModeUpdate, _: AuthenticatedSession = Depends(require_authenticated_session)):
    global MOCK_CALLS
    if data.mode == "live":
        if not data.confirm_live_mode:
            raise HTTPException(status_code=400, detail="Explicit confirmation is required to select live mode.")
        if not _live_calls_allowed():
            raise HTTPException(status_code=409, detail="Live mode is locked. Configure ALLOW_REAL_CALLS=true on the backend only after Twilio credentials and a verified test recipient are ready.")
        MOCK_CALLS = False
        twilio_service.MOCK_CALLS = False
    else:
        MOCK_CALLS = True
        twilio_service.MOCK_CALLS = True
    return {"mode": "mock" if MOCK_CALLS else "live", "mock_calls": MOCK_CALLS, "live_calls_allowed": _live_calls_allowed()}


@app.get("/api/calls", dependencies=[Depends(require_authenticated_session)])
def get_calls(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    rows, total = _read_json_page("calls", limit, offset)
    _set_pagination_headers(response, total, limit, offset)
    return rows


@app.get("/api/voice/outcomes", dependencies=[Depends(require_authenticated_session)])
def get_voice_outcomes(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    rows, total = _read_json_page("voice_outcomes", limit, offset)
    _set_pagination_headers(response, total, limit, offset)
    return rows


@app.get("/api/voice/sessions", dependencies=[Depends(require_authenticated_session)])
def get_voice_sessions(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    rows, total = _read_json_page("voice_sessions", limit, offset)
    _set_pagination_headers(response, total, limit, offset)
    return rows


def _find_action_in_db(connection: sqlite3.Connection, action_id: str) -> dict | None:
    row = connection.execute(
        "SELECT data FROM actions WHERE action_id=?", (action_id,)
    ).fetchone()
    return json.loads(row["data"]) if row else None


def _store_action_in_db(connection: sqlite3.Connection, action: dict) -> None:
    connection.execute(
        "INSERT INTO actions(action_id,data) VALUES(?,?) "
        "ON CONFLICT(action_id) DO UPDATE SET data=excluded.data",
        (action["id"], json.dumps(action)),
    )


def _record_event_action_transition(
    connection: sqlite3.Connection,
    action: dict,
    event_name: str,
    at: str,
    **details,
) -> None:
    """Persist linked event incident/dispatch audit data in the action transaction."""
    incident_id = action.get("incident_id")
    if not incident_id:
        return
    row = connection.execute(
        "SELECT data FROM event_incidents WHERE id=?", (incident_id,)
    ).fetchone()
    if not row:
        return
    incident = json.loads(row["data"])
    incident.setdefault("timeline", []).append({
        "event": event_name,
        "action_id": action["id"],
        "at": at,
        **details,
    })
    incident["updated_at"] = at
    if action.get("type") == "team_lead_followup" and event_name == "action_execution_completed":
        # A lead follow-up is complete, but the participant's arrival is not confirmed.
        if incident.get("status") not in {"arrived", "resolved"}:
            incident["status"] = "followup_completed"
    if action.get("type") == "participant_call" and event_name == "action_execution_started":
        if incident.get("status") not in {"arrived", "resolved"}:
            incident["status"] = "contact_pending"
    connection.execute(
        "UPDATE event_incidents SET data=? WHERE id=?",
        (json.dumps(incident), incident_id),
    )

    dispatch_id = action.get("dispatch_id")
    if dispatch_id:
        dispatch_row = connection.execute(
            "SELECT data FROM event_dispatches WHERE id=?", (dispatch_id,)
        ).fetchone()
        if dispatch_row:
            dispatch = json.loads(dispatch_row["data"])
            dispatch.setdefault("timeline", []).append({
                "event": event_name,
                "action_id": action["id"],
                "at": at,
                **details,
            })
            dispatch["updated_at"] = at
          
            if details.get("call_sid"):
                dispatch["call_sid"] = details["call_sid"]
            if event_name == "action_execution_failed" and action.get("type") == "participant_call":
                dispatch["status"] = "needs_help"
                if incident.get("status") == "contact_pending":
                    incident["status"] = "needs_help"
                    connection.execute(
                        "UPDATE event_incidents SET data=? WHERE id=?",
                        (json.dumps(incident), incident_id),
                    )
            connection.execute(
                "UPDATE event_dispatches SET data=? WHERE id=?",
                (json.dumps(dispatch), dispatch_id),
            )


@app.get("/api/actions", dependencies=[Depends(require_authenticated_session)])
def get_actions(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    with get_db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        total = connection.execute(
            "SELECT COUNT(*) AS total FROM actions"
        ).fetchone()["total"]
        rows = connection.execute(
            "SELECT data FROM actions ORDER BY rowid DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        page = [
            _recover_action_if_stale(connection, json.loads(row["data"]))
            for row in rows
        ]
    _set_pagination_headers(response, int(total), limit, offset)
    return page


@app.get("/api/incidents", dependencies=[Depends(require_authenticated_session)])
def get_incidents(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    rows, total = _read_json_page("incidents", limit, offset)
    _set_pagination_headers(response, total, limit, offset)
    return rows


@app.get("/api/room-changes", dependencies=[Depends(require_authenticated_session)])
def get_room_changes(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    rows, total = _read_json_page("room_changes", limit, offset)
    _set_pagination_headers(response, total, limit, offset)
    return rows


@app.post("/api/room-changes")
def create_room_change(
    data: RoomChangeCreate,
    _: AuthenticatedSession = Depends(require_authenticated_session),
):
    if not data.team.strip() or not data.current.strip() or not data.requested.strip():
        raise HTTPException(
            status_code=400,
            detail="Team, current room, and requested room are required.",
        )

    now = utc_now()
    room_change = {
        "id": next_room_change_id(),
        "team": data.team.strip(),
        "current": data.current.strip(),
        "requested": data.requested.strip(),
        "status": data.status,
        "created_at": now,
        "updated_at": now,
    }
    save_room_change(room_change)
    return room_change


@app.patch("/api/room-changes/{room_change_id}/status")
def update_room_change_status(
    room_change_id: str,
    data: RoomChangeUpdate,
    _: AuthenticatedSession = Depends(require_authenticated_session),
):
    room_changes = get_room_change_records()
    room_change = next(
        (item for item in room_changes if item["id"] == room_change_id),
        None,
    )
    if room_change is None:
        raise HTTPException(status_code=404, detail="Room change not found.")

    room_change["status"] = data.status
    room_change["updated_at"] = utc_now()
    save_room_change(room_change)
    return {"success": True, "room_change": room_change}


@app.get("/api/actions/{action_id}", dependencies=[Depends(require_authenticated_session)])
def get_action(action_id: str):
    # Query SQLite directly; a lookup must not clear/replace the shared cache.
    with get_db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        action = _find_action_in_db(connection, action_id)
        if action is not None:
            action = _recover_action_if_stale(connection, action)
    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return action


@app.patch("/api/actions/{action_id}/status")
def update_action_status(
    action_id: str,
    data: ActionStatusUpdate,
    _: AuthenticatedSession = Depends(require_authenticated_session),
):
    # BEGIN IMMEDIATE serializes the read/check/write across request threads
    # and server workers. This also finds event follow-ups without a prior GET.
    with ACTIONS_LOCK:
        with get_db_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            action = _find_action_in_db(connection, action_id)
            if action is None:
                raise HTTPException(status_code=404, detail="Action not found")
            action = _recover_action_if_stale(connection, action)

            current_status = action["status"]
            requested_status = data.status
            allowed_statuses = ALLOWED_TRANSITIONS.get(current_status, [])
            if requested_status not in allowed_statuses:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Cannot change action from {current_status} to "
                        f"{requested_status}. Allowed transitions: {allowed_statuses}"
                    ),
                )

            updated_at = utc_now()
            action["status"] = requested_status
            action["updated_at"] = updated_at
            action.setdefault("status_history", []).append({
                "status": requested_status,
                "timestamp": updated_at,
            })
            _store_action_in_db(connection, action)
            if requested_status in {"Approved", "Rejected"}:
                _record_event_action_transition(
                    connection,
                    action,
                    "approval_granted" if requested_status == "Approved" else "approval_rejected",
                    updated_at,
                    status=requested_status,
                )

    return {
        "success": True,
        "message": f"Action {action_id} updated to {requested_status}",
        "action": action,
    }


def _complete_action_execution(
    action_id: str,
    execution_token: str,
    execution_record: dict,
) -> dict:
    """Complete an action only when the caller still owns its execution claim."""
    with ACTIONS_LOCK:
        with get_db_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            latest = _find_action_in_db(connection, action_id)
            if (
                latest is None
                or latest.get("status") != "Executing"
                or latest.get("execution_token") != execution_token
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Action execution claim was lost; refresh the action.",
                )
            completed_at = execution_record["completed_at"]
            latest["execution"] = execution_record
            latest.setdefault("execution_history", []).append(execution_record)
            latest.pop("execution_started_at", None)
            latest.pop("execution_token", None)
            latest["status"] = "Completed"
            latest["updated_at"] = completed_at
            latest.setdefault("status_history", []).append({
                "status": "Completed",
                "timestamp": completed_at,
            })
            _store_action_in_db(connection, latest)
            _record_event_action_transition(
                connection,
                latest,
                "action_execution_completed",
                completed_at,
                status="Completed",
                call_sid=execution_record.get("call_sid"),
            )
    return latest


def _fail_action_execution(
    action_id: str,
    execution_token: str,
    error_message: str,
) -> dict:
    """Persist a failed execution immediately, but only for its owning worker."""
    failed_at = utc_now()
    execution_record = {
        "mode": "simulation",
        "status": "failed",
        "success": False,
        "message": error_message,
        "started_at": None,
        "completed_at": failed_at,
        "real_world_action_performed": False,
    }
    with ACTIONS_LOCK:
        with get_db_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            latest = _find_action_in_db(connection, action_id)
            if (
                latest is None
                or latest.get("status") != "Executing"
                or latest.get("execution_token") != execution_token
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Action execution claim was lost; refresh the action.",
                )
            latest["execution"] = execution_record
            latest.setdefault("execution_history", []).append(execution_record)
            latest.pop("execution_started_at", None)
            latest.pop("execution_token", None)
            latest["status"] = "Failed"
            latest["updated_at"] = failed_at
            latest.setdefault("status_history", []).append({
                "status": "Failed",
                "timestamp": failed_at,
            })
            _store_action_in_db(connection, latest)
            _record_event_action_transition(
                connection, latest, "action_execution_failed", failed_at, status="Failed"
            )
    return latest


@app.post("/api/actions/{action_id}/execute")
def execute_action(
    action_id: str,
    data: ActionExecuteRequest | None = None,
    _: AuthenticatedSession = Depends(require_authenticated_session),
):
    data = data or ActionExecuteRequest()
    logger.info("Action execution requested", extra={"action_id": action_id})
    to_number = (data.to_number or "").strip()
    participant_name = data.participant_name.strip() or "Participant"

    if to_number and not re.fullmatch(r"\+[1-9]\d{7,14}", to_number):
        raise HTTPException(
            status_code=422,
            detail="to_number must use E.164 international format.",
        )

    # Live calls require both an explicit per-action confirmation and a server-side opt-in.
    # This keeps real-world calling disabled by default, including on fresh deployments.
    real_calls_enabled = os.getenv("ALLOW_REAL_CALLS", "false").strip().lower() in {"1", "true", "yes", "on"}
    if not MOCK_CALLS and (not data.confirm_real_call or not real_calls_enabled):
        raise HTTPException(
            status_code=409,
            detail=(
                "Real outbound calls require confirm_real_call=true and "
                "ALLOW_REAL_CALLS=true on the server."
            ),
        )
    if data.confirm_real_call and (MOCK_CALLS or not real_calls_enabled):
        raise HTTPException(
            status_code=409,
            detail="Real outbound calls are not enabled by the server.",
        )

    supported_types = {
        "help_incident", "team_notification", "organizer_review",
        "team_lead_followup", "late_arrival_update", "participant_call",
    }

    # Claim the execution atomically and give this worker a unique fencing token.
    with ACTIONS_LOCK:
        with get_db_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            action = _find_action_in_db(connection, action_id)
            if action is None:
                raise HTTPException(status_code=404, detail="Action not found")
            action = _recover_action_if_stale(connection, action)
            if action.get("type") not in supported_types:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported action type: {action.get('type')}",
                )
            if action["status"] != "Approved":
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Only Approved actions can be executed. "
                        f"Current status: {action['status']}"
                    ),
                )
            if action.get("execution") and action["execution"].get("success"):
                raise HTTPException(
                    status_code=409,
                    detail="This action already completed successfully.",
                )

            started_at = utc_now()
            execution_token = uuid.uuid4().hex
            action["status"] = "Executing"
            action["execution_started_at"] = started_at
            action["execution_token"] = execution_token
            action["updated_at"] = started_at
            action.setdefault("status_history", []).append({
                "status": "Executing",
                "timestamp": started_at,
            })
            _store_action_in_db(connection, action)
            _record_event_action_transition(
                connection, action, "action_execution_started", started_at, status="Executing"
            )

    logger.info("Action execution claimed", extra={"action_id": action_id})
    call_record = None
    action_type = action["type"]
    call_action_types = {"help_incident", "participant_call", "team_lead_followup"}
    if action_type in call_action_types:
        to_number = to_number or (action.get("to_number") or "").strip()
        participant_name = action.get("participant_name") or participant_name

    if action_type in call_action_types and not MOCK_CALLS and not to_number:
        failure_message = "Real call action has no configured recipient number."
        _fail_action_execution(action_id, execution_token, failure_message)
        raise HTTPException(status_code=409, detail=failure_message)

    if action_type in call_action_types and to_number:
        try:
            call_result = start_outbound_call(
                to_number=to_number,
                participant_name=participant_name,
                idempotency_key=action_id,
            )
            expected_mode = "mock" if MOCK_CALLS else "twilio"
            if not call_result.get("success") or call_result.get("mode") != expected_mode:
                raise RuntimeError(
                    call_result.get(
                        "error",
                        f"Outbound call did not return a successful {expected_mode} result.",
                    )
                )
            call_sid = call_result.get("call_sid")
            if not call_sid:
                raise RuntimeError("Outbound call provider returned no call SID.")
            now = utc_now()
            call_record = {
                "id": call_sid,
                "call_sid": call_sid,
                "name": participant_name,
                "team": action.get("team", "Not assigned"),
                "status": call_result.get("status", "queued"),
                "phoneNumber": to_number,
                "createdAt": now,
                "mode": expected_mode,
                "incident_id": action.get("incident_id"),
                "action_id": action_id,
                "participant_id": action.get("participant_id"),
            }
            save_call(call_record)
        except Exception as error:
            failure_message = f"Outbound call failed: {error}"
            logger.exception("Outbound call failed", extra={"action_id": action_id})
            _fail_action_execution(action_id, execution_token, failure_message)
            raise HTTPException(status_code=502, detail=failure_message) from error
        outcome = (
            f"Real Twilio call initiated for {participant_name}."
            if not MOCK_CALLS
            else f"Mock outbound call queued for {participant_name}. No real-world call was placed."
        )
    elif action_type in call_action_types:
        outcome = (
            "Simulation successful: assistance request for "
            f"{action.get('room_number') or 'an unspecified location'} "
            "was prepared for the event operations team."
        )
    elif action_type == "team_notification":
        outcome = "Simulation successful: a team notification was prepared for delivery."
    elif action_type == "organizer_review":
        outcome = "Simulation successful: the participant response was prepared for organizer review."
    else:
        outcome = (
            "Simulation successful: the organizer dispatch queue was updated "
            f"with an ETA of {action.get('eta_minutes')} minutes for "
            f"{action.get('participant_name', 'the participant')}."
        )

    completed_at = utc_now()
    execution_mode = call_record.get("mode") if call_record else "simulation"
    execution_record = {
        "mode": execution_mode,
        "status": call_record.get("status", "simulated") if call_record else "simulated",
        "success": True,
        "message": outcome,
        "started_at": started_at,
        "completed_at": completed_at,
        "real_world_action_performed": bool(call_record and call_record.get("mode") == "twilio"),
    }
    if call_record:
        execution_record["call_sid"] = call_record["call_sid"]
        execution_record["to_number_masked"] = (
            "*" * max(0, len(to_number) - 4) + to_number[-4:]
        )
    completed_action = _complete_action_execution(
        action_id, execution_token, execution_record
    )
    logger.info("Action execution completed", extra={"action_id": action_id})

    return {
        "success": True,
        "message": "Action execution completed.",
        "execution": execution_record,
        "action": completed_action,
        "call": call_record,
        "mock_call": call_record if call_record and call_record.get("mode") == "mock" else None,
    }


@app.post("/api/calls/outbound")
def create_outbound_call(
    data: OutboundCallRequest,
    _: AuthenticatedSession = Depends(require_authenticated_session),
):
    if not MOCK_CALLS:
        raise HTTPException(status_code=409, detail="Direct real calls are disabled. Create and approve an Action Queue item first.")
    result = start_outbound_call(
        to_number=data.to_number,
        participant_name=data.participant_name,
    )

    if result.get("success"):
        now = utc_now()
        call_sid = result.get("call_sid")
        call_id = call_sid or f"CALL-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        call_record = {
            "id": call_id,
            "name": data.participant_name,
            "team": "Not assigned",
            "status": "Calling" if result.get("mode") == "real" else "Queued",
            "phoneNumber": data.to_number,
            "createdAt": now,
            "mode": result.get("mode", "unknown"),
            "call_sid": call_sid,
        }
        save_call(call_record)
        result["call_record"] = call_record

    return result


@app.post("/api/participant-response")
def participant_response(
    data: ParticipantMessage,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    _: AuthenticatedSession = Depends(require_authenticated_session),
):
    if not idempotency_key:
        if os.getenv("APP_ENV", "development").lower() in {"production", "prod"}:
            raise HTTPException(
                status_code=400,
                detail="Idempotency-Key is required for participant submissions.",
            )
        idempotency_key = "dev:" + hashlib.sha256(
            data.message.strip().casefold().encode("utf-8")
        ).hexdigest()

    existing = find_voice_outcome_by_idempotency_key(idempotency_key)
    if existing is not None:
        return existing

    result = process_participant_response(data.message)

    if result.get("intent") == "unknown":
        result["needs_review"] = True
        result["status"] = "needs_review"
    else:
        result["needs_review"] = False
        result["status"] = "processed"

    generated_actions = generate_actions(result)
    saved_result = {
        **result,
        "actions": generated_actions,
        "idempotency_key": idempotency_key,
    }
    save_voice_outcome(saved_result)

    return saved_result


@app.get("/api/participant-responses", dependencies=[Depends(require_authenticated_session)])
def get_participant_responses(
    response: Response = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    rows, total = _read_json_page("voice_outcomes", limit, offset)
    _set_pagination_headers(response, total, limit, offset)
    return rows


async def _validate_twilio_webhook(request: Request) -> None:
    """Reject voice callbacks that do not carry a valid Twilio signature."""
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    if not auth_token:
        logger.error("Twilio webhook rejected: TWILIO_AUTH_TOKEN is not configured")
        raise HTTPException(
            status_code=503,
            detail="Twilio webhook validation is not configured.",
        )
    signature = request.headers.get("X-Twilio-Signature")
    if not signature:
        logger.warning("Twilio webhook rejected: missing signature")
        raise HTTPException(status_code=403, detail="Missing Twilio signature.")

    public_base_url = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    if public_base_url:
        webhook_url = f"{public_base_url}{request.url.path}"
        if request.url.query:
            webhook_url = f"{webhook_url}?{request.url.query}"
    else:
        webhook_url = str(request.url)

    form_data = dict(await request.form())
    validator = RequestValidator(auth_token)
    if not validator.validate(webhook_url, form_data, signature):
        logger.warning("Twilio webhook rejected: invalid signature")
        raise HTTPException(status_code=403, detail="Invalid Twilio signature.")


@app.get("/api/voice/incoming")
def voice_incoming_get():
    return Response(content=build_voice_greeting(), media_type="application/xml")


def _handle_voice_incoming(call_sid: str, from_number: str) -> str:
    call_record = find_call_by_sid(call_sid)
    if call_record:
        call_record["status"] = "Connected"
        call_record["connectedAt"] = utc_now()
        call_record["updatedAt"] = utc_now()
        save_call(call_record)
    session = {
        "call_sid": call_sid,
        "participant_name": (call_record or {}).get("name", "Participant"),
        "team": (call_record or {}).get("team", "Not assigned"),
        "phone_number": from_number or (call_record or {}).get("phoneNumber"),
        "stage": "awaiting_initial_response",
        "last_intent": None,
        "eta_minutes": None,
        "updated_at": utc_now(),
    }
    save_voice_session(call_sid, session)
    return build_voice_greeting()


def _handle_voice_response(speech_text: str, call_sid: str) -> str:
    call_record = find_call_by_sid(call_sid) or {}
    session = get_voice_session(call_sid) or {
        "call_sid": call_sid,
        "participant_name": call_record.get("name", "Participant"),
        "team": call_record.get("team", "Not assigned"),
        "stage": "awaiting_initial_response",
        "eta_minutes": None,
    }
    result = process_voice_response(speech_text)
    analysis = result["analysis"]

    if not speech_text:
        # Silence on the initial prompt is still an operational outcome.
        analysis["needs_review"] = True
        analysis["status"] = "needs_review"
        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Response><Say language="en-IN">'
            'Sorry, I could not understand your response. Goodbye.'
            '</Say></Response>'
        )
    else:
        twiml = result["twiml"]
    analysis["participant_name"] = session.get("participant_name", "Participant")
    analysis["team"] = session.get("team", "Not assigned")
    analysis["call_sid"] = call_sid

    session["last_intent"] = analysis.get("intent")
    session["last_message"] = speech_text
    session["updated_at"] = utc_now()
    if not speech_text:
        session["stage"] = "response_needs_review"
        session["eta_minutes"] = None
    elif analysis.get("intent") == "late_arrival" and analysis.get("eta_minutes") is None:
        session["stage"] = "awaiting_eta"
    else:
        session["stage"] = "response_recorded"
        session["eta_minutes"] = analysis.get("eta_minutes")
    save_voice_session(call_sid, session)

    update_call_from_voice(call_sid, analysis)
    generated_actions = generate_actions(analysis, include_eta_action=False)
    if analysis.get("eta_minutes") is not None and analysis.get("available") is True:
        dispatch_action = create_late_arrival_dispatch(analysis)
        if dispatch_action:
            generated_actions.append(dispatch_action)
    save_voice_outcome({
        "stage": "initial_response",
        **analysis,
        "actions": generated_actions,
        "session_stage": session["stage"],
    })
    return twiml


def _handle_voice_eta(speech_text: str, call_sid: str) -> str:
    session = get_voice_session(call_sid)
    if not session:
        session = {
            "call_sid": call_sid,
            "participant_name": "Participant",
            "team": "Not assigned",
            "stage": "awaiting_eta",
        }

    result = process_eta_response(speech_text)
    analysis = result["analysis"]
    analysis.update({
        "participant_name": session.get("participant_name", "Participant"),
        "team": session.get("team", "Not assigned"),
        "call_sid": call_sid,
        "previous_message": session.get("last_message"),
    })

    session["eta_minutes"] = analysis.get("eta_minutes")
    session["eta_message"] = speech_text
    session["stage"] = "eta_recorded" if analysis.get("eta_minutes") is not None else "eta_needs_review"
    session["updated_at"] = utc_now()
    save_voice_session(call_sid, session)

    update_call_from_voice(call_sid, analysis)
    generated_actions = generate_actions(analysis, include_eta_action=False)
    if analysis.get("eta_minutes") is not None:
        dispatch_action = create_late_arrival_dispatch(analysis)
        if dispatch_action:
            generated_actions.append(dispatch_action)
    save_voice_outcome({
        "stage": "eta_response",
        **analysis,
        "actions": generated_actions,
        "session_stage": session["stage"],
    })
    return result["twiml"]


@app.post("/api/voice/incoming")
async def voice_incoming(
    request: Request,
    CallSid: str = Form(default=""),
    From: str = Form(default=""),
):
    call_token = _call_sid_context.set(CallSid or "-")
    try:
        await _validate_twilio_webhook(request)
        logger.info("Accepted Twilio incoming voice webhook")
        twiml = await anyio.to_thread.run_sync(_handle_voice_incoming, CallSid, From)
        return Response(content=twiml, media_type="application/xml")
    except HTTPException as error:
        logger.warning("Rejected Twilio incoming voice webhook status=%s detail=%s", error.status_code, error.detail)
        raise
    except Exception:
        logger.exception("Twilio incoming voice webhook processing failed")
        raise
    finally:
        _call_sid_context.reset(call_token)


@app.post("/api/voice/respond")
async def voice_respond(
    request: Request,
    SpeechResult: str = Form(default=""),
    CallSid: str = Form(default=""),
):
    call_token = _call_sid_context.set(CallSid or "-")
    try:
        await _validate_twilio_webhook(request)
        logger.info("Accepted Twilio participant-response webhook")
        twiml = await anyio.to_thread.run_sync(
            _handle_voice_response, (SpeechResult or "").strip(), CallSid
        )
        return Response(content=twiml, media_type="application/xml")
    except HTTPException as error:
        logger.warning("Rejected Twilio participant-response webhook status=%s detail=%s", error.status_code, error.detail)
        raise
    except Exception:
        logger.exception("Twilio participant-response webhook processing failed")
        raise
    finally:
        _call_sid_context.reset(call_token)


@app.post("/api/voice/eta")
async def voice_eta(
    request: Request,
    SpeechResult: str = Form(default=""),
    CallSid: str = Form(default=""),
):
    call_token = _call_sid_context.set(CallSid or "-")
    try:
        await _validate_twilio_webhook(request)
        logger.info("Accepted Twilio ETA webhook")
        twiml = await anyio.to_thread.run_sync(
            _handle_voice_eta, SpeechResult or "", CallSid
        )
        return Response(content=twiml, media_type="application/xml")
    except HTTPException as error:
        logger.warning("Rejected Twilio ETA webhook status=%s detail=%s", error.status_code, error.detail)
        raise
    except Exception:
        logger.exception("Twilio ETA webhook processing failed")
        raise
    finally:
        _call_sid_context.reset(call_token)
