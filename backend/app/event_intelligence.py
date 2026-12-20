"""Persistent event-intelligence workflows for CampusConnect.

This module deliberately uses SQLite and deterministic rules so the demo works
without external AI services. All notifications are queued as actions; this
module never places a real phone call.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(tags=["event intelligence"])
DB_PATH = Path(os.getenv("CAMPUSCONNECT_DB_PATH", Path(__file__).resolve().parent / "campusconnect.db"))


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db() -> None:
    with connect() as db:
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
        """)


init_db()


def put(table: str, key: str, value: dict[str, Any], key_column: str = "id") -> None:
    if table not in {"event_teams", "event_incidents", "event_dispatches", "event_room_changes"}:
        raise ValueError("Unsupported table")
    with connect() as db:
        if table == "event_dispatches":
            db.execute(
                "INSERT INTO event_dispatches(id, incident_id, data) VALUES(?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET incident_id=excluded.incident_id, data=excluded.data",
                (key, value.get("incident_id"), json.dumps(value)),
            )
        else:
            db.execute(
                f"INSERT INTO {table}(id,data) VALUES(?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                (key, json.dumps(value)),
            )


def all_rows(table: str) -> list[dict[str, Any]]:
    if table not in {"event_teams", "event_incidents", "event_dispatches", "event_room_changes"}:
        raise ValueError("Unsupported table")
    with connect() as db:
        rows = db.execute(f"SELECT data FROM {table} ORDER BY rowid DESC").fetchall()
    return [json.loads(row["data"]) for row in rows]


def get_row(table: str, item_id: str) -> dict[str, Any] | None:
    if table not in {"event_teams", "event_incidents", "event_dispatches", "event_room_changes"}:
        raise ValueError("Unsupported table")
    with connect() as db:
        row = db.execute(f"SELECT data FROM {table} WHERE id=?", (item_id,)).fetchone()
    return json.loads(row["data"]) if row else None


class IncidentCreate(BaseModel):
    team_id: str
    participant_id: str | None = None
    kind: str = "missing_participant"
    description: str
    priority: int = Field(default=2, ge=1, le=5)


class DispatchResponse(BaseModel):
    message: str = ""
    eta: str | None = None
    arrived: bool = False
    needs_help: bool = False


class RoomChangeCreate(BaseModel):
    old_room: str
    new_room: str
    affected_team_ids: list[str] | None = None
    reason: str = "Room change"


class AcknowledgeRequest(BaseModel):
    acknowledged_by: str = "team lead"


def parse_eta_minutes(text: str) -> int | None:
    """Parse simple spoken/text ETAs while rejecting room numbers and seconds."""
    s = text.lower().strip()
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
             "forty five": 45, "sixty": 60}
    for phrase, number in sorted(words.items(), key=lambda x: -len(x[0])):
        s = re.sub(rf"\b{re.escape(phrase)}\b", str(number), s)
    hours = re.search(r"\b(\d+(?:\.\d+)?)\s*(hours?|hrs?)\b", s)
    minutes = re.search(r"\b(\d+)\s*(minutes?|mins?)\b", s)
    if "second" in s or "sec" in s:
        return None
    if hours or minutes:
        total = int(float(hours.group(1)) * 60) if hours else 0
        if minutes:
            total += int(minutes.group(1))
        if 0 < total <= 24 * 60:
            return total
        return None
    # Bare number is accepted only with explicit ETA context and no room marker.
    if not re.search(r"\b(room|hall|block|floor)\b", s):
        bare = re.search(r"\b(?:in|within|after)\s+(\d{1,3})\b", s)
        if bare and 0 < int(bare.group(1)) <= 240:
            return int(bare.group(1))
    return None


@router.post("/api/event/seed-demo")
def seed_demo() -> dict[str, Any]:
    """Idempotently seed a small synthetic event for judging/demo."""
    teams = [
        {"id": "TEAM-12", "name": "Team 12", "lead_name": "Aarav",
         "lead_phone": "+910000000012", "presentation_at": "14:30",
         "room": "A-204", "participants": [
             {"id": "P12-A", "name": "Riya", "phone": "+910000000121", "status": "present"},
             {"id": "P12-B", "name": "Kabir", "phone": "+910000000122", "status": "missing"}]},
        {"id": "TEAM-08", "name": "Team 08", "lead_name": "Meera",
         "lead_phone": "+910000000008", "presentation_at": "13:45",
         "room": "A-205", "participants": [
             {"id": "P08-A", "name": "Dev", "phone": "+910000000081", "status": "present"}]},
        {"id": "TEAM-04", "name": "Team 04", "lead_name": "Ishaan",
         "lead_phone": "+910000000004", "presentation_at": "15:00",
         "room": "B-101", "participants": [
             {"id": "P04-A", "name": "Anya", "phone": "+910000000041", "status": "present"}]},
    ]
    for team in teams:
        put("event_teams", team["id"], team)
    return {"success": True, "teams_seeded": len(teams), "mode": "synthetic_demo"}


@router.get("/api/event/teams")
def list_teams() -> list[dict[str, Any]]:
    return all_rows("event_teams")


@router.get("/api/event/incidents")
def list_incidents() -> list[dict[str, Any]]:
    return all_rows("event_incidents")


@router.post("/api/event/incidents")
def create_incident(data: IncidentCreate) -> dict[str, Any]:
    team = get_row("event_teams", data.team_id)
    if not team:
        raise HTTPException(404, "Team not found")
    incident = {"id": "INC-" + uuid.uuid4().hex[:10].upper(),
                **data.model_dump(), "team_name": team["name"],
                "status": "open", "created_at": now(), "updated_at": now(),
                "timeline": [{"event": "incident_created", "at": now()}]}
    put("event_incidents", incident["id"], incident)
    return incident


@router.post("/api/event/incidents/{incident_id}/dispatch")
def dispatch_incident(incident_id: str) -> dict[str, Any]:
    incident = get_row("event_incidents", incident_id)
    if not incident:
        raise HTTPException(404, "Incident not found")
    team = get_row("event_teams", incident["team_id"])
    participant = next((p for p in team.get("participants", [])
                        if p["id"] == incident.get("participant_id")), None)
    dispatch = {"id": "DSP-" + uuid.uuid4().hex[:10].upper(),
                "incident_id": incident_id, "team_id": team["id"],
                "participant_id": incident.get("participant_id"),
                "participant_name": participant["name"] if participant else "Participant",
                "status": "queued", "attempts": 0, "eta_minutes": None,
                "created_at": now(), "updated_at": now(),
                "timeline": [{"event": "dispatch_queued", "at": now()}]}
    put("event_dispatches", dispatch["id"], dispatch)
    incident["status"] = "contact_pending"
    incident["updated_at"] = now()
    incident["timeline"].append({"event": "dispatch_queued", "dispatch_id": dispatch["id"], "at": now()})
    put("event_incidents", incident_id, incident)
    return {"dispatch": dispatch, "call_mode": "mock_or_manual",
            "note": "Dispatch queued. Connect this record to the approved Twilio action workflow before placing a real call."}


@router.get("/api/event/dispatches")
def list_dispatches() -> list[dict[str, Any]]:
    return all_rows("event_dispatches")


@router.post("/api/event/dispatches/{dispatch_id}/response")
def record_dispatch_response(dispatch_id: str, data: DispatchResponse) -> dict[str, Any]:
    dispatch = get_row("event_dispatches", dispatch_id)
    if not dispatch:
        raise HTTPException(404, "Dispatch not found")
    eta = parse_eta_minutes(data.eta or data.message)
    dispatch["attempts"] += 1
    dispatch["updated_at"] = now()
    if data.arrived:
        dispatch["status"] = "arrived"
    elif data.needs_help:
        dispatch["status"] = "needs_help"
    elif eta is not None:
        dispatch["status"] = "eta_received"
        dispatch["eta_minutes"] = eta
    else:
        dispatch["status"] = "needs_clarification"
    dispatch["timeline"].append({"event": "participant_response", "message": data.message,
                                 "eta_minutes": eta, "at": now()})
    put("event_dispatches", dispatch_id, dispatch)
    incident = get_row("event_incidents", dispatch["incident_id"])
    if incident:
        incident["status"] = dispatch["status"]
        incident["updated_at"] = now()
        incident["timeline"].append({"event": "participant_response", "dispatch_id": dispatch_id,
                                     "status": dispatch["status"], "at": now()})
        put("event_incidents", incident["id"], incident)
    return {"success": True, "dispatch": dispatch, "incident": incident,
            "organizer_action_required": dispatch["status"] in {"needs_help", "needs_clarification"}}


@router.post("/api/event/dispatches/{dispatch_id}/follow-up")
def create_lead_followup(dispatch_id: str) -> dict[str, Any]:
    dispatch = get_row("event_dispatches", dispatch_id)
    if not dispatch:
        raise HTTPException(404, "Dispatch not found")
    team = get_row("event_teams", dispatch["team_id"])
    created = now()
    followup = {
        "id": "ACTION-" + uuid.uuid4().hex[:12].upper(),
        "type": "team_lead_followup",
        "team_id": team["id"],
        "team": team["name"],
        "team_name": team["name"],
        "dispatch_id": dispatch_id,
        "description": f"Follow up with {team['lead_name']} about {dispatch['participant_name']}.",
        "original_message": "Participant dispatch requires team-lead follow-up.",
        "room_number": None,
        "status": "Pending",
        "created_at": created,
        "updated_at": created,
        "status_history": [{"status": "Pending", "timestamp": created}],
        "execution": None,
        "execution_history": [],
    }
    with connect() as db:
        db.execute(
            "INSERT INTO actions(action_id, data) VALUES(?, ?) "
            "ON CONFLICT(action_id) DO NOTHING",
            (followup["id"], json.dumps(followup)),
        )
    dispatch["timeline"].append({"event": "team_lead_followup_requested", "action_id": followup["id"], "at": now()})
    dispatch["updated_at"] = now()
    put("event_dispatches", dispatch_id, dispatch)
    return {"success": True, "organizer_action": followup,
            "note": "Approval required before any real-world contact."}


@router.post("/api/event/room-changes")
def create_room_change(data: RoomChangeCreate) -> dict[str, Any]:
    teams = all_rows("event_teams")
    affected = [t for t in teams if (not data.affected_team_ids or t["id"] in data.affected_team_ids)
                and t.get("room") == data.old_room]
    # Earlier presentation slots are notified first.
    affected.sort(key=lambda t: t.get("presentation_at", "99:99"))
    change = {"id": "ROOM-" + uuid.uuid4().hex[:10].upper(),
              "old_room": data.old_room, "new_room": data.new_room,
              "reason": data.reason, "status": "in_progress",
              "created_at": now(), "total_teams": len(affected),
              "acknowledged": 0, "dispatches": []}
    for team in affected:
        item = {"id": "RND-" + uuid.uuid4().hex[:10].upper(),
                "team_id": team["id"], "team_name": team["name"],
                "presentation_at": team.get("presentation_at"),
                "message": f"{team['name']}: your room has changed from {data.old_room} to {data.new_room}.",
                "status": "pending", "created_at": now()}
        change["dispatches"].append(item)
    put("event_room_changes", change["id"], change)
    return change


@router.get("/api/event/room-changes")
def list_room_changes() -> list[dict[str, Any]]:
    return all_rows("event_room_changes")


@router.post("/api/event/room-changes/{change_id}/ack/{dispatch_id}")
def acknowledge_room_change(change_id: str, dispatch_id: str, data: AcknowledgeRequest) -> dict[str, Any]:
    change = get_row("event_room_changes", change_id)
    if not change:
        raise HTTPException(404, "Room change not found")
    item = next((d for d in change["dispatches"] if d["id"] == dispatch_id), None)
    if not item:
        raise HTTPException(404, "Team notification not found")
    if item["status"] != "acknowledged":
        item["status"] = "acknowledged"
        item["acknowledged_by"] = data.acknowledged_by
        item["acknowledged_at"] = now()
        change["acknowledged"] += 1
    change["status"] = "completed" if change["acknowledged"] == change["total_teams"] else "in_progress"
    put("event_room_changes", change_id, change)
    return change


@router.get("/api/event/summary")
def event_summary() -> dict[str, Any]:
    incidents = all_rows("event_incidents")
    dispatches = all_rows("event_dispatches")
    changes = all_rows("event_room_changes")
    return {"teams": len(all_rows("event_teams")), "open_incidents": sum(i["status"] not in {"arrived", "resolved"} for i in incidents),
            "active_dispatches": sum(d["status"] not in {"arrived", "closed"} for d in dispatches),
            "room_changes": len(changes),
            "room_notifications_acknowledged": sum(c["acknowledged"] for c in changes),
            "room_notifications_total": sum(c["total_teams"] for c in changes)}
