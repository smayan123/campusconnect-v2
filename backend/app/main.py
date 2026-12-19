
from datetime import datetime, timezone
from contextlib import contextmanager
import json
import sqlite3
from pathlib import Path
from typing import Literal

from fastapi import Body, FastAPI, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from app.ai.agent import process_participant_response
from app.ai.voice_handler import (
    build_voice_greeting,
    process_voice_response,
    process_eta_response,
)
from app.twilio_service import MOCK_CALLS, start_outbound_call
from app.event_intelligence import router as event_intelligence_router


print("CAMPUSCONNECT MAIN.PY LOADED")


app = FastAPI(
    title="CampusConnect API",
    description="Backend API for CampusConnect event operations",
    version="1.1.0",
)

app.include_router(event_intelligence_router)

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


class ActionStatusUpdate(BaseModel):
    status: Literal[
        "Approved",
        "Rejected",
        "Executing",
        "Completed",
        "Failed",
        "Pending",
    ]


class ActionExecutionRequest(BaseModel):
    to_number: str | None = None
    participant_name: str = "Participant"
    confirm_real_call: bool = False


CALLS = [
    {
        "id": "CALL-001",
        "name": "Participant 12B",
        "team": "Team 12",
        "status": "Calling",
    },
    {
        "id": "CALL-002",
        "name": "Team Lead 08",
        "team": "Team 08",
        "status": "Connected",
    },
    {
        "id": "CALL-003",
        "name": "Participant 04A",
        "team": "Team 04",
        "status": "Waiting",
    },
]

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

        action_rows = connection.execute(
            "SELECT data FROM actions ORDER BY rowid"
        ).fetchall()
        outcome_rows = connection.execute(
            "SELECT data FROM voice_outcomes ORDER BY id"
        ).fetchall()

    ACTIONS.clear()
    ACTIONS.extend(json.loads(row["data"]) for row in action_rows)

    VOICE_OUTCOMES.clear()
    VOICE_OUTCOMES.extend(json.loads(row["data"]) for row in outcome_rows)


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


def next_action_id():
    highest_number = 0
    for action in ACTIONS:
        try:
            number = int(action["id"].split("-")[-1])
            highest_number = max(highest_number, number)
        except (KeyError, ValueError, AttributeError):
            continue
    return f"ACTION-{highest_number + 1:03d}"


# Load previously saved records whenever the API starts.
initialize_database()


ALLOWED_TRANSITIONS = {
    "Pending": ["Approved", "Rejected"],
    "Approved": ["Executing", "Rejected"],
    "Executing": ["Completed", "Failed"],
    "Failed": ["Pending"],
    "Completed": [],
    "Rejected": [],
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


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
    return {
        "message": "CampusConnect API is running"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy"
    }


@app.get("/api/calls")
def get_calls():
    return CALLS


@app.get("/api/voice/outcomes")
def get_voice_outcomes():
    return VOICE_OUTCOMES


@app.get("/api/actions")
def get_actions():
    return ACTIONS


@app.get("/api/actions/{action_id}")
def get_action(action_id: str):
    action = next(
        (item for item in ACTIONS if item["id"] == action_id),
        None,
    )

    if action is None:
        raise HTTPException(
            status_code=404,
            detail="Action not found",
        )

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
        raise HTTPException(
            status_code=404,
            detail="Action not found",
        )

    current_status = action["status"]
    requested_status = data.status

    allowed_statuses = ALLOWED_TRANSITIONS.get(
        current_status,
        [],
    )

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
def execute_action(
    action_id: str,
    data: ActionExecutionRequest = Body(default=ActionExecutionRequest()),
):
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

    if action.get("execution") is not None and action.get("execution", {}).get("success"):
        raise HTTPException(
            status_code=409,
            detail="This action already completed successfully.",
        )

    action_type = action["type"]
    now = utc_now()
    action["status"] = "Executing"
    action["updated_at"] = now
    action["status_history"].append({"status": "Executing", "timestamp": now})
    save_action(action)

    # A phone number opts a help incident into the outbound-call workflow.
    # Without one, the existing safe simulation behavior remains.
    if action_type == "help_incident" and data.to_number:
        to_number = data.to_number.strip()

        if not to_number.startswith("+") or not to_number[1:].isdigit():
            raise HTTPException(
                status_code=422,
                detail="Enter the phone number in international format, e.g. +14155550123.",
            )

        # Real calls require explicit request confirmation AND MOCK_CALLS=false.
        if not MOCK_CALLS and not data.confirm_real_call:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Real calls are disabled for this request. Set "
                    "confirm_real_call=true only when you explicitly intend "
                    "to place a real call."
                ),
            )

        call_result = start_outbound_call(
            to_number=to_number,
            participant_name=data.participant_name,
        )

        call_success = bool(call_result.get("success"))
        call_mode = call_result.get("mode", "unknown")
        masked_number = (
            f"{'*' * max(len(to_number) - 4, 0)}{to_number[-4:]}"
        )

        if call_success:
            execution_record = {
                "mode": call_mode,
                "status": "call_initiated",
                "success": True,
                "message": (
                    "Mock outbound call queued successfully."
                    if call_mode == "mock"
                    else "Twilio accepted the outbound call request."
                ),
                "call_sid": call_result.get("call_sid"),
                "to_number_masked": masked_number,
                "started_at": now,
                "completed_at": utc_now(),
                "real_world_action_performed": call_mode == "twilio",
            }

            CALLS.append({
                "id": f"CALL-{len(CALLS) + 1:03d}",
                "name": data.participant_name,
                "team": "Not assigned",
                "status": call_result.get("status", "Queued"),
            })
        else:
            execution_record = {
                "mode": call_mode,
                "status": "call_failed",
                "success": False,
                "message": call_result.get(
                    "error", "Outbound call could not be started."
                ),
                "to_number_masked": masked_number,
                "started_at": now,
                "completed_at": utc_now(),
                "real_world_action_performed": False,
            }

    else:
        if action_type == "help_incident":
            outcome = (
                "Simulation successful: assistance request for "
                f"{action.get('room_number') or 'an unspecified location'} "
                "was prepared for the event operations team. "
                "No phone number was supplied, so no call was placed."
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
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported action type: {action_type}",
            )

        execution_record = {
            "mode": "simulation",
            "status": "simulated",
            "success": True,
            "message": outcome,
            "started_at": now,
            "completed_at": utc_now(),
            "real_world_action_performed": False,
        }

    action["execution"] = execution_record
    action.setdefault("execution_history", []).append(execution_record)
    final_status = "Completed" if execution_record["success"] else "Failed"
    action["status"] = final_status
    action["updated_at"] = utc_now()
    action["status_history"].append({"status": final_status, "timestamp": action["updated_at"]})
    save_action(action)

    return {
        "success": execution_record["success"],
        "message": "Action execution recorded.",
        "execution": execution_record,
        "action": action,
    }


@app.post("/api/calls/outbound")
def create_outbound_call(data: OutboundCallRequest):
    # Direct outbound calls bypass organizer approval. Keep this endpoint
    # intentionally disabled; use an approved Action Queue item instead.
    raise HTTPException(
        status_code=409,
        detail="Direct calls are disabled. Create an organizer action, approve it, then execute it.",
    )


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
@app.post("/api/voice/incoming")
def voice_incoming():
    return Response(
        content=build_voice_greeting(),
        media_type="application/xml",
    )


@app.post("/api/voice/respond")
def voice_respond(SpeechResult: str = Form(default="")):
    if not SpeechResult.strip():
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Response><Say language="en-IN">'
            'Sorry, I could not understand your response. Goodbye.'
            '</Say></Response>'
        )

        return Response(
            content=xml,
            media_type="application/xml",
        )

    result = process_voice_response(SpeechResult)

    # Turn actionable voice intents into organizer-visible Action Queue items.
    # generate_actions() persists each created action in SQLite.
    analysis = result["analysis"]
    generated_actions = generate_actions(analysis)

    save_voice_outcome({
        "stage": "initial_response",
        **analysis,
        "actions": generated_actions,
    })

    return Response(
        content=result["twiml"],
        media_type="application/xml",
    )


@app.post("/api/voice/eta")
def voice_eta(SpeechResult: str = Form(default="")):
    result = process_eta_response(SpeechResult)

    save_voice_outcome({
        "stage": "eta_response",
        **result["analysis"],
    })

    return Response(
        content=result["twiml"],
        media_type="application/xml",
    )
