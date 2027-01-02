"""Team leader check-in links and volunteer-verified attendance."""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import event_intelligence, event_setup
from app.auth import require_authenticated_session

admin_router = APIRouter(
    prefix="/api/event/check-in",
    tags=["team check-in"],
    dependencies=[Depends(require_authenticated_session)],
)
public_router = APIRouter(prefix="/api/public/team-check-in", tags=["team check-in"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_team(team_id: str) -> dict[str, Any]:
    with event_setup.connect() as db:
        row = db.execute("SELECT data FROM event_teams WHERE id=?", (team_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Team not found")
    return json.loads(row["data"])


def _write_team(team: dict[str, Any]) -> None:
    with event_setup.connect() as db:
        db.execute(
            "UPDATE event_teams SET data=? WHERE id=?",
            (json.dumps(team), team["id"]),
        )


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _attendance_status(team: dict[str, Any]) -> str:
    statuses = [p.get("status", "unchecked") for p in team.get("participants", [])]
    return (
        "complete" if statuses and all(s in {"present", "absent"} for s in statuses)
        else "partial" if any(s in {"present", "absent"} for s in statuses)
        else "unchecked"
    )


class LeaderSubmission(BaseModel):
    leader_name: str = Field(min_length=1, max_length=120)
    arrived: bool
    reported_participant_ids: list[str] = Field(default_factory=list, max_length=6)
    note: str = Field(default="", max_length=500)


class AttendanceVerification(BaseModel):
    participant_id: str = Field(min_length=1)
    status: str
    verifier: str = Field(min_length=1, max_length=120)


@admin_router.post("/{team_id}/link")
def create_leader_link(team_id: str) -> dict[str, str]:
    team = _read_team(team_id)
    token = secrets.token_urlsafe(32)
    team["check_in_token_hash"] = _token_hash(token)
    team["check_in_link_created_at"] = _now()
    _write_team(team)
    return {"team_id": team_id, "token": token, "path": f"/team-check-in/{token}"}


@public_router.get("/{token}")
def get_leader_check_in(token: str) -> dict[str, Any]:
    digest = _token_hash(token)
    for team in event_setup._read_all("event_teams", "id"):
        if secrets.compare_digest(str(team.get("check_in_token_hash", "")), digest):
            return {
                "team_id": team["id"],
                "team_name": team["name"],
                "participants": [{"id": p["id"], "name": p["name"]} for p in team.get("participants", [])],
                "submitted": bool(team.get("leader_check_in")),
            }
    raise HTTPException(404, "This check-in link is invalid or has been replaced")


@public_router.post("/{token}")
def submit_leader_check_in(token: str, data: LeaderSubmission) -> dict[str, Any]:
    digest = _token_hash(token)
    with event_setup.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("SELECT id,data FROM event_teams").fetchall()
        selected = None
        for row in rows:
            candidate = json.loads(row["data"])
            if secrets.compare_digest(str(candidate.get("check_in_token_hash", "")), digest):
                selected = candidate
                break
        if selected is None:
            raise HTTPException(404, "This check-in link is invalid or has been replaced")
        participant_ids = {p["id"] for p in selected.get("participants", [])}
        if not set(data.reported_participant_ids).issubset(participant_ids):
            raise HTTPException(422, "Reported participants must belong to this team")
        submitted_at = _now()
        selected["leader_check_in"] = {
            "leader_name": data.leader_name.strip(),
            "arrived": data.arrived,
            "reported_participant_ids": data.reported_participant_ids,
            "note": data.note.strip(),
            "submitted_at": submitted_at,
        }
        selected.setdefault("attendance_history", []).append({
            "event": "leader_submission",
            "at": submitted_at,
            "arrived": data.arrived,
            "reported_participant_ids": data.reported_participant_ids,
        })
        db.execute("UPDATE event_teams SET data=? WHERE id=?", (json.dumps(selected), selected["id"]))
    return {
        "success": True,
        "team_id": selected["id"],
        "submitted_at": submitted_at,
        "message": "Check-in received. Attendance remains unverified until a volunteer confirms each participant.",
    }


@admin_router.get("/teams")
def list_check_in_teams() -> list[dict[str, Any]]:
    teams = event_setup._read_all("event_teams", "id")
    return [{
        "id": team["id"],
        "name": team["name"],
        "room": team.get("room"),
        "leader_check_in": team.get("leader_check_in"),
        "participants": team.get("participants", []),
        "attendance_status": team.get("attendance_status", _attendance_status(team)),
    } for team in teams]


@admin_router.post("/{team_id}/verify")
def verify_participant(team_id: str, data: AttendanceVerification) -> dict[str, Any]:
    if data.status not in {"present", "absent"}:
        raise HTTPException(422, "status must be present or absent")

    incident = None
    with event_setup.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT data FROM event_teams WHERE id=?", (team_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Team not found")
        team = json.loads(row["data"])
        participant = next(
            (p for p in team.get("participants", []) if p.get("id") == data.participant_id),
            None,
        )
        if participant is None:
            raise HTTPException(404, "Participant not found in selected team")

        verified_at = _now()
        previous = participant.get("status", "unchecked")
        participant["status"] = data.status
        participant["checked_in_at"] = verified_at if data.status == "present" else None
        participant["attendance_verified_by"] = data.verifier.strip()
        participant["attendance_verified_at"] = verified_at
        team.setdefault("attendance_history", []).append({
            "event": "volunteer_verification",
            "participant_id": data.participant_id,
            "previous_status": previous,
            "status": data.status,
            "verified_by": data.verifier.strip(),
            "at": verified_at,
        })

        if data.status == "absent":
            rows = db.execute("SELECT id,data FROM event_incidents").fetchall()
            for incident_row in rows:
                candidate = json.loads(incident_row["data"])
                if (
                    candidate.get("team_id") == team_id
                    and candidate.get("participant_id") == data.participant_id
                    and candidate.get("status") not in {"arrived", "resolved", "closed"}
                ):
                    incident = candidate
                    break
            if incident is None:
                incident = {
                    "id": "INC-" + uuid.uuid4().hex[:10].upper(),
                    "team_id": team_id,
                    "participant_id": data.participant_id,
                    "kind": "missing_participant",
                    "description": f"{participant['name']} was verified absent by {data.verifier.strip()}.",
                    "priority": 2,
                    "team_name": team["name"],
                    "participant_name": participant["name"],
                    "status": "open",
                    "created_at": verified_at,
                    "updated_at": verified_at,
                    "source": "volunteer_attendance_verification",
                    "timeline": [{
                        "event": "incident_created_from_verified_absence",
                        "participant_id": data.participant_id,
                        "verified_by": data.verifier.strip(),
                        "at": verified_at,
                    }],
                }
                event_intelligence._write_json(db, "event_incidents", incident["id"], incident)
                team.setdefault("attendance_history", []).append({
                    "event": "missing_participant_incident_created",
                    "participant_id": data.participant_id,
                    "incident_id": incident["id"],
                    "at": verified_at,
                })
            participant["missing_incident_id"] = incident["id"]
        else:
            # A later volunteer-confirmed arrival resolves the active missing incident.
            rows = db.execute("SELECT id,data FROM event_incidents").fetchall()
            for incident_row in rows:
                candidate = json.loads(incident_row["data"])
                if (
                    candidate.get("team_id") == team_id
                    and candidate.get("participant_id") == data.participant_id
                    and candidate.get("kind") == "missing_participant"
                    and candidate.get("status") not in {"arrived", "resolved", "closed"}
                ):
                    resolved_at = _now()
                    candidate["status"] = "resolved"
                    candidate["updated_at"] = resolved_at
                    candidate.setdefault("timeline", []).append({
                        "event": "participant_verified_present",
                        "participant_id": data.participant_id,
                        "verified_by": data.verifier.strip(),
                        "at": resolved_at,
                    })
                    event_intelligence._write_json(
                        db, "event_incidents", candidate["id"], candidate
                    )
                    incident = candidate
                    team.setdefault("attendance_history", []).append({
                        "event": "missing_participant_incident_resolved",
                        "participant_id": data.participant_id,
                        "incident_id": candidate["id"],
                        "at": resolved_at,
                    })
                    break

        team["attendance_status"] = _attendance_status(team)
        db.execute(
            "UPDATE event_teams SET data=? WHERE id=?",
            (json.dumps(team), team_id),
        )

    return {
        "success": True,
        "team_id": team_id,
        "participant": participant,
        "attendance_status": team["attendance_status"],
        "incident": incident,
    }
