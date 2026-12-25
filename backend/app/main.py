from datetime import datetime, timezone
from contextlib import contextmanager
import json
import sqlite3
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from app.ai.agent import process_participant_response
from app.ai.voice_handler import (
    build_voice_greeting,
    process_voice_response,
    process_eta_response,
)
from app.twilio_service import start_outbound_call


print("CAMPUSCONNECT MAIN.PY LOADED")


app = FastAPI(
    title="CampusConnect API",
    description="Backend API for CampusConnect event operations",
    version="1.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ParticipantMessage(BaseModel):
    message: str


class OutboundCallRequest(BaseModel):
    to_number: str
    participant_name: str = "Participant"


class ExecuteActionRequest(BaseModel):
    to_number: str = ""
    participant_name: str = "Participant"
    confirm_real_call: bool = False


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


# Live call records are loaded from SQLite; no demo calls are pre-seeded.
CALLS = []

VOICE_OUTCOMES = []
ACTIONS = []

# SQLite database is stored beside this file:
# backend/app/campusconnect.db
DATABASE_PATH = Path(__file__).resolve().parent / "campusconnect.db"


@contextmanager
def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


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

        call_rows = connection.execute(
            "SELECT data FROM calls ORDER BY rowid DESC"
        ).fetchall()
        action_rows = connection.execute(
            "SELECT data FROM actions ORDER BY rowid"
        ).fetchall()
        outcome_rows = connection.execute(
            "SELECT data FROM voice_outcomes ORDER BY id"
        ).fetchall()

    CALLS.clear()
    CALLS.extend(json.loads(row["data"]) for row in call_rows)

    ACTIONS.clear()
    ACTIONS.extend(json.loads(row["data"]) for row in action_rows)

    VOICE_OUTCOMES.clear()
    VOICE_OUTCOMES.extend(json.loads(row["data"]) for row in outcome_rows)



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
    VOICE_OUTCOMES.append(outcome)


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

    for index, existing in enumerate(CALLS):
        if existing.get("id") == call_sid:
            CALLS[index] = call
            break
    else:
        CALLS.insert(0, call)
    return call


def create_late_arrival_dispatch(analysis: dict):
    """Create one persistent organizer dispatch action per Twilio call."""
    call_sid = analysis.get("call_sid")
    eta = analysis.get("eta_minutes")
    if eta is None:
        return None

    for action in ACTIONS:
        if (
            action.get("type") == "late_arrival_update"
            and action.get("call_sid") == call_sid
        ):
            action.update({
                "eta_minutes": eta,
                "description": (
                    f"{analysis.get('participant_name', 'Participant')} from "
                    f"{analysis.get('team', 'their team')} expects to arrive "
                    f"in {eta} minutes. Organizer dispatch update required."
                ),
                "updated_at": utc_now(),
            })
            save_action(action)
            return action

    now = utc_now()
    action = create_action(
        action_type="late_arrival_update",
        description=(
            f"{analysis.get('participant_name', 'Participant')} from "
            f"{analysis.get('team', 'their team')} expects to arrive "
            f"in {eta} minutes. Organizer dispatch update required."
        ),
        original_message=(
            analysis.get("original_message")
            or analysis.get("previous_message")
            or analysis.get("eta_message", "")
        ),
    )
    action.update({
        "call_sid": call_sid,
        "participant_name": analysis.get("participant_name", "Participant"),
        "team": analysis.get("team", "Not assigned"),
        "eta_minutes": eta,
        "created_at": now,
        "updated_at": now,
    })
    save_action(action)
    return action


def next_action_id():
    highest_number = 0
    for action in ACTIONS:
        try:
            number = int(action["id"].split("-")[-1])
            highest_number = max(highest_number, number)
        except (KeyError, ValueError, AttributeError):
            continue
    return f"ACTION-{highest_number + 1:03d}"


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


# Load previously saved records whenever the API starts.
initialize_database()


ALLOWED_TRANSITIONS = {
    "Pending": ["Approved", "Rejected", "Executing"],
    "Approved": ["Executing", "Rejected"],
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
    now = utc_now()

    action = {
        "id": next_action_id(),
        "type": action_type,
        "description": description,
        "original_message": original_message,
        "room_number": room_number,
        "status": "Pending",
        "created_at": now,
        "updated_at": now,
        "status_history": [
            {
                "status": "Pending",
                "timestamp": now,
            }
        ],
        "execution": None,
        "execution_history": [],
    }

    ACTIONS.append(action)
    save_action(action)

    if action_type in {"help_incident", "organizer_review"}:
        create_incident_from_action(action)

    return action


def generate_actions(result: dict) -> list:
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

    return generated_actions


@app.get("/")
def home():
    return {"message": "CampusConnect API is running"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/api/calls")
def get_calls():
    # Return persisted call attempts newest first.
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT data FROM calls ORDER BY rowid DESC"
        ).fetchall()
    return [json.loads(row["data"]) for row in rows]


@app.get("/api/voice/outcomes")
def get_voice_outcomes():
    with get_db_connection() as connection:
        rows = connection.execute("SELECT data FROM voice_outcomes ORDER BY id").fetchall()
    return [json.loads(row["data"]) for row in rows]


@app.get("/api/voice/sessions")
def get_voice_sessions():
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT data FROM voice_sessions ORDER BY rowid DESC"
        ).fetchall()
    return [json.loads(row["data"]) for row in rows]


@app.get("/api/actions")
def get_actions():
    return ACTIONS


@app.get("/api/incidents")
def get_incidents():
    return get_incident_records()


@app.get("/api/room-changes")
def get_room_changes():
    return get_room_change_records()


@app.post("/api/room-changes")
def create_room_change(data: RoomChangeCreate):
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


@app.get("/api/actions/{action_id}")
def get_action(action_id: str):
    action = next(
        (item for item in ACTIONS if item["id"] == action_id),
        None,
    )

    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")

    return action


@app.patch("/api/actions/{action_id}/status")
def update_action_status(
    action_id: str,
    data: ActionStatusUpdate,
):
    action = next(
        (item for item in ACTIONS if item["id"] == action_id),
        None,
    )

    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")

    current_status = action["status"]
    requested_status = data.status

    allowed_statuses = ALLOWED_TRANSITIONS.get(current_status, [])

    if requested_status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot change action from {current_status} "
                f"to {requested_status}. "
                f"Allowed transitions: {allowed_statuses}"
            ),
        )

    now = utc_now()
    action["status"] = requested_status
    action["updated_at"] = now
    action["status_history"].append({
        "status": requested_status,
        "timestamp": now,
    })
    save_action(action)

    return {
        "success": True,
        "message": f"Action {action_id} updated to {requested_status}",
        "action": action,
    }


@app.post("/api/actions/{action_id}/execute")
def execute_action(action_id: str, data: ExecuteActionRequest):
    action = next(
        (item for item in ACTIONS if item["id"] == action_id),
        None,
    )

    if action is None:
        raise HTTPException(status_code=404, detail="Action not found")

    if action["status"] != "Approved":
        raise HTTPException(
            status_code=409,
            detail=(
                "Only Approved actions can be executed. "
                f"Current status: {action['status']}"
            ),
        )

    if action.get("execution") is not None:
        raise HTTPException(
            status_code=409,
            detail="This action already has an execution record.",
        )

    action_type = action["type"]

    call_result = None
    if action_type == "help_incident" and data.to_number:
        from app.twilio_service import MOCK_CALLS
        import re
        if not re.fullmatch(r"\+[1-9]\d{7,14}", data.to_number):
            raise HTTPException(status_code=422, detail="Invalid international phone number")
        if not MOCK_CALLS and not data.confirm_real_call:
            raise HTTPException(status_code=409, detail="Real call confirmation required")
        call_result = start_outbound_call(data.to_number, data.participant_name)
        if not call_result.get("success"):
            raise HTTPException(status_code=502, detail="Call could not be started")
        now = utc_now()
        call = {"id": call_result["call_sid"], "call_sid": call_result["call_sid"],
                "name": data.participant_name, "team": action.get("team", "Not assigned"),
                "status": "Calling" if call_result["mode"] == "twilio" else "Queued",
                "phoneNumber": data.to_number, "createdAt": now, "mode": call_result["mode"]}
        save_call(call)
        CALLS.insert(0, call)
        outcome = "Call queued (" + call_result["mode"] + ")."
    elif action_type == "help_incident":
        raise HTTPException(status_code=422, detail="Recipient number required")
        outcome = (
            "Simulation successful: assistance request for "
            f"{action.get('room_number') or 'an unspecified location'} "
            "was prepared for the event operations team."
        )
    elif action_type == "team_notification":
        outcome = (
            "Simulation successful: a team notification was prepared "
            "for delivery."
        )
    elif action_type == "organizer_review":
        outcome = (
            "Simulation successful: the participant response was "
            "prepared for organizer review."
        )
    elif action_type == "late_arrival_update":
        outcome = (
            "Simulation successful: the organizer dispatch queue was updated "
            f"with an ETA of {action.get('eta_minutes')} minutes for "
            f"{action.get('participant_name', 'the participant')}."
        )
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported action type: {action_type}",
        )

    now = utc_now()
    execution_record = {
        "mode": call_result["mode"] if call_result else "simulation",
        "call_sid": call_result.get("call_sid") if call_result else None,
        "status": "queued" if call_result else "simulated",
        "success": True,
        "message": outcome,
        "started_at": now,
        "completed_at": now,
        "real_world_action_performed": bool(call_result and call_result["mode"] == "twilio"),
    }

    action["execution"] = execution_record
    action["execution_history"].append(execution_record)
    action["updated_at"] = now
    save_action(action)

    return {
        "success": True,
        "message": "Action execution recorded.",
        "execution": execution_record,
        "action": action,
    }


@app.post("/api/calls/outbound")
def create_outbound_call(data: OutboundCallRequest):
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
            "status": "Calling" if result.get("mode") == "twilio" else "Queued",
            "phoneNumber": data.to_number,
            "createdAt": now,
            "mode": result.get("mode", "unknown"),
            "call_sid": call_sid,
        }
        save_call(call_record)
        CALLS.insert(0, call_record)
        result["call_record"] = call_record

    return result


@app.post("/api/participant-response")
def participant_response(data: ParticipantMessage):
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
    }
    save_voice_outcome(saved_result)

    return saved_result


@app.get("/api/participant-responses")
def get_participant_responses():
    return VOICE_OUTCOMES


@app.get("/api/voice/incoming")
def voice_incoming_get():
    return Response(content=build_voice_greeting(), media_type="application/xml")


@app.post("/api/voice/incoming")
def voice_incoming(CallSid: str = Form(default=""), From: str = Form(default="")):
    call_record = find_call_by_sid(CallSid)
    if call_record:
        call_record["status"] = "Connected"
        call_record["connectedAt"] = utc_now()
        call_record["updatedAt"] = utc_now()
        save_call(call_record)
        for index, existing in enumerate(CALLS):
            if existing.get("id") == CallSid:
                CALLS[index] = call_record
                break
    session = {
        "call_sid": CallSid,
        "participant_name": (call_record or {}).get("name", "Participant"),
        "team": (call_record or {}).get("team", "Not assigned"),
        "phone_number": From or (call_record or {}).get("phoneNumber"),
        "stage": "awaiting_initial_response",
        "last_intent": None,
        "eta_minutes": None,
        "updated_at": utc_now(),
    }
    save_voice_session(CallSid, session)
    return Response(content=build_voice_greeting(), media_type="application/xml")


@app.post("/api/voice/respond")
def voice_respond(
    SpeechResult: str = Form(default=""),
    CallSid: str = Form(default=""),
):
    if not SpeechResult.strip():
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Response><Say language="en-IN">'
            'Sorry, I could not understand your response. Goodbye.'
            '</Say></Response>'
        )
        return Response(content=xml, media_type="application/xml")

    session = get_voice_session(CallSid) or {
        "call_sid": CallSid,
        "participant_name": (find_call_by_sid(CallSid) or {}).get("name", "Participant"),
        "team": (find_call_by_sid(CallSid) or {}).get("team", "Not assigned"),
        "stage": "awaiting_initial_response",
        "eta_minutes": None,
    }
    result = process_voice_response(SpeechResult)
    analysis = result["analysis"]
    analysis["participant_name"] = session.get("participant_name", "Participant")
    analysis["team"] = session.get("team", "Not assigned")
    analysis["call_sid"] = CallSid

    session["last_intent"] = analysis.get("intent")
    session["last_message"] = SpeechResult
    session["updated_at"] = utc_now()
    if analysis.get("intent") == "late_arrival" and analysis.get("eta_minutes") is None:
        session["stage"] = "awaiting_eta"
    else:
        session["stage"] = "response_recorded"
        session["eta_minutes"] = analysis.get("eta_minutes")
    save_voice_session(CallSid, session)

    update_call_from_voice(CallSid, analysis)
    generated_actions = generate_actions(analysis)
    if analysis.get("intent") == "late_arrival" and analysis.get("eta_minutes") is not None:
        dispatch_action = create_late_arrival_dispatch(analysis)
        if dispatch_action:
            generated_actions.append(dispatch_action)
    save_voice_outcome({
        "stage": "initial_response",
        **analysis,
        "actions": generated_actions,
        "session_stage": session["stage"],
    })
    return Response(content=result["twiml"], media_type="application/xml")


@app.post("/api/voice/eta")
def voice_eta(
    SpeechResult: str = Form(default=""),
    CallSid: str = Form(default=""),
):
    session = get_voice_session(CallSid)
    if not session:
        session = {
            "call_sid": CallSid,
            "participant_name": "Participant",
            "team": "Not assigned",
            "stage": "awaiting_eta",
        }

    result = process_eta_response(SpeechResult)
    analysis = result["analysis"]
    analysis.update({
        "participant_name": session.get("participant_name", "Participant"),
        "team": session.get("team", "Not assigned"),
        "call_sid": CallSid,
        "previous_message": session.get("last_message"),
    })

    session["eta_minutes"] = analysis.get("eta_minutes")
    session["eta_message"] = SpeechResult
    session["stage"] = "eta_recorded" if analysis.get("eta_minutes") is not None else "eta_needs_review"
    session["updated_at"] = utc_now()
    save_voice_session(CallSid, session)

    update_call_from_voice(CallSid, analysis)
    generated_actions = generate_actions(analysis)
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
    return Response(content=result["twiml"], media_type="application/xml")
