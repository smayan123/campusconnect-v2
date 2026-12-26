from datetime import datetime, timezone
import json
import sqlite3
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

router = APIRouter(prefix="/api/attendance")
DB = Path(__file__).resolve().parent / "campusconnect.db"

def now():
    return datetime.now(timezone.utc).isoformat()

def connect():
    db = sqlite3.connect(DB)
    db.execute("CREATE TABLE IF NOT EXISTS team_attendance (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
    return db

def save(record):
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO team_attendance VALUES (?, ?)", (record["id"], json.dumps(record)))
    db.close()

def get(id):
    with connect() as db:
        row = db.execute("SELECT data FROM team_attendance WHERE id=?", (id,)).fetchone()
    db.close()
    if not row:
        raise HTTPException(404, "Team not found")
    return json.loads(row[0])

class TeamCreate(BaseModel):
    team: str = Field(min_length=1, max_length=100)

class Report(BaseModel):
    status: Literal["Arrived", "Delayed"]
    eta_minutes: int | None = Field(default=None, ge=1, le=1440)

@router.get("")
def list_teams():
    with connect() as db:
        rows = db.execute("SELECT data FROM team_attendance").fetchall()
    db.close()
    return [json.loads(row[0]) for row in rows]

@router.post("")
def create_team(data: TeamCreate):
    if not data.team.strip():
        raise HTTPException(400, "Team name required")
    record = dict(id=str(uuid4()), team=data.team.strip(), status="Awaiting check-in", eta_minutes=None, updated_at=now())
    save(record)
    return record

@router.post("/{id}/report")
def report(id: str, data: Report):
    record = get(id)
    if record["status"] == "Verified present":
        raise HTTPException(409, "Already verified")
    if data.status == "Delayed" and data.eta_minutes is None:
        raise HTTPException(400, "ETA required")
    record.update(status="Arrival reported" if data.status == "Arrived" else "Delayed",
                  eta_minutes=data.eta_minutes if data.status == "Delayed" else None, updated_at=now())
    save(record)
    return record

@router.post("/{id}/verify")
def verify(id: str):
    record = get(id)
    if record["status"] != "Arrival reported":
        raise HTTPException(409, "Leader must report arrival first")
    record.update(status="Verified present", updated_at=now())
    save(record)
    return record
