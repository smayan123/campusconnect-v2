"""Event foundation: configurable schedule, synthetic teams, rooms, judges and contacts.

Seed data is deliberately synthetic. It contains no real participant contact details
and never marks a participant present or missing by default.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import require_authenticated_session

router = APIRouter(
    prefix="/api/event/setup",
    tags=["event setup"],
    dependencies=[Depends(require_authenticated_session)],
)
DB_PATH = Path(os.getenv(
    "CAMPUSCONNECT_DB_PATH",
    str(Path(__file__).resolve().parent / "campusconnect.db"),
))

DEFAULT_MILESTONES = [
    {"id": "registration-closes", "title": "Registration closes", "day": 1, "time": "08:00"},
    {"id": "checkin-opens", "title": "Team check-in opens", "day": 1, "time": "08:00"},
    {"id": "checkin-closes", "title": "Team check-in closes", "day": 1, "time": "09:00"},
    {"id": "opening-ceremony", "title": "Opening ceremony", "day": 1, "time": "09:30"},
    {"id": "hackathon-starts", "title": "Hackathon starts", "day": 1, "time": "10:00"},
    {"id": "lunch", "title": "Lunch", "day": 1, "time": "13:00"},
    {"id": "dinner", "title": "Dinner", "day": 1, "time": "20:00"},
    {"id": "judging-starts", "title": "Judging starts", "day": 2, "time": "09:00"},
    {"id": "judging-ends", "title": "Judging ends", "day": 2, "time": "12:00"},
    {"id": "results", "title": "Results", "day": 2, "time": "14:00"},
    {"id": "event-ends", "title": "Event ends", "day": 2, "time": "15:00"},
]


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS event_teams (
            id TEXT PRIMARY KEY, data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_setup_config (
            config_id TEXT PRIMARY KEY CHECK(config_id = 'default'),
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_setup_rooms (
            room_number TEXT PRIMARY KEY,
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_setup_judges (
            judge_id TEXT PRIMARY KEY,
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_setup_contacts (
            contact_id TEXT PRIMARY KEY,
            data TEXT NOT NULL
        );
        """)


def _save(db: sqlite3.Connection, table: str, key_column: str, key: str, value: dict[str, Any]) -> None:
    db.execute(
        f"INSERT INTO {table}({key_column}, data) VALUES(?, ?) "
        f"ON CONFLICT({key_column}) DO UPDATE SET data=excluded.data",
        (key, json.dumps(value)),
    )


def seed_foundation() -> dict[str, int | str]:
    """Idempotently create 50 synthetic teams, 200 participants, 70 rooms and 10 judges."""
    init_db()
    teams_seeded = participants_seeded = rooms_seeded = judges_seeded = contacts_seeded = 0
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        team_names = [
        "ByteForce",
        "CodeCrafters",
        "Quantum Quokkas",
        "Debug Dynasty",
        "Pixel Pioneers",
        "Neural Nomads",
        "Stack Smashers",
        "The AlgoRhythms",
        "Binary Bandits",
        "Cloud Chasers",
        "Ctrl Alt Elite",
        "Syntax Squad",
        "Data Dragons",
        "Logic Legends",
        "Circuit Breakers",
        "Tech Titans",
        "Kernel Kings",
        "Cache Crew",
        "Runtime Rebels",
        "Bit Brigade",
        "Code Comets",
        "NexGen Ninjas",
        "The Bug Slayers",
        "Hash Hustlers",
        "Prompt Pirates",
        "AI Avengers",
        "Loop Legends",
        "Digital Dreamers",
        "The Merge Masters",
        "Hackstreet Boys",
        "Null Pointers",
        "The Dev Divas",
        "Byte Sized",
        "404 Founders",
        "The Innovators",
        "Script Society",
        "Model Mavericks",
        "Root Access",
        "The Data Drivers",
        "Cyber Cyclones",
        "Full Stack Falcons",
        "The Recursives",
        "Cloud Cartel",
        "The Test Pilots",
        "Vision Voyagers",
        "Agile Alchemists",
        "The Optimizers",
        "Code Orbit",
        "Techtonic",
        "Infinite Loopers"
    ]
    participant_names = [
        "Aarav Sharma",
        "Aarav Rao",
        "Aarav Nair",
        "Aarav Iyer",
        "Aarav Reddy",
        "Aarav Mehta",
        "Aarav Patel",
        "Aarav Kulkarni",
        "Aarav Shetty",
        "Aarav Das",
        "Aadhya Sharma",
        "Aadhya Rao",
        "Aadhya Nair",
        "Aadhya Iyer",
        "Aadhya Reddy",
        "Aadhya Mehta",
        "Aadhya Patel",
        "Aadhya Kulkarni",
        "Aadhya Shetty",
        "Aadhya Das",
        "Aditya Sharma",
        "Aditya Rao",
        "Aditya Nair",
        "Aditya Iyer",
        "Aditya Reddy",
        "Aditya Mehta",
        "Aditya Patel",
        "Aditya Kulkarni",
        "Aditya Shetty",
        "Aditya Das",
        "Ananya Sharma",
        "Ananya Rao",
        "Ananya Nair",
        "Ananya Iyer",
        "Ananya Reddy",
        "Ananya Mehta",
        "Ananya Patel",
        "Ananya Kulkarni",
        "Ananya Shetty",
        "Ananya Das",
        "Arjun Sharma",
        "Arjun Rao",
        "Arjun Nair",
        "Arjun Iyer",
        "Arjun Reddy",
        "Arjun Mehta",
        "Arjun Patel",
        "Arjun Kulkarni",
        "Arjun Shetty",
        "Arjun Das",
        "Avni Sharma",
        "Avni Rao",
        "Avni Nair",
        "Avni Iyer",
        "Avni Reddy",
        "Avni Mehta",
        "Avni Patel",
        "Avni Kulkarni",
        "Avni Shetty",
        "Avni Das",
        "Dev Sharma",
        "Dev Rao",
        "Dev Nair",
        "Dev Iyer",
        "Dev Reddy",
        "Dev Mehta",
        "Dev Patel",
        "Dev Kulkarni",
        "Dev Shetty",
        "Dev Das",
        "Diya Sharma",
        "Diya Rao",
        "Diya Nair",
        "Diya Iyer",
        "Diya Reddy",
        "Diya Mehta",
        "Diya Patel",
        "Diya Kulkarni",
        "Diya Shetty",
        "Diya Das",
        "Ishaan Sharma",
        "Ishaan Rao",
        "Ishaan Nair",
        "Ishaan Iyer",
        "Ishaan Reddy",
        "Ishaan Mehta",
        "Ishaan Patel",
        "Ishaan Kulkarni",
        "Ishaan Shetty",
        "Ishaan Das",
        "Ishita Sharma",
        "Ishita Rao",
        "Ishita Nair",
        "Ishita Iyer",
        "Ishita Reddy",
        "Ishita Mehta",
        "Ishita Patel",
        "Ishita Kulkarni",
        "Ishita Shetty",
        "Ishita Das",
        "Kabir Sharma",
        "Kabir Rao",
        "Kabir Nair",
        "Kabir Iyer",
        "Kabir Reddy",
        "Kabir Mehta",
        "Kabir Patel",
        "Kabir Kulkarni",
        "Kabir Shetty",
        "Kabir Das",
        "Kavya Sharma",
        "Kavya Rao",
        "Kavya Nair",
        "Kavya Iyer",
        "Kavya Reddy",
        "Kavya Mehta",
        "Kavya Patel",
        "Kavya Kulkarni",
        "Kavya Shetty",
        "Kavya Das",
        "Krish Sharma",
        "Krish Rao",
        "Krish Nair",
        "Krish Iyer",
        "Krish Reddy",
        "Krish Mehta",
        "Krish Patel",
        "Krish Kulkarni",
        "Krish Shetty",
        "Krish Das",
        "Meera Sharma",
        "Meera Rao",
        "Meera Nair",
        "Meera Iyer",
        "Meera Reddy",
        "Meera Mehta",
        "Meera Patel",
        "Meera Kulkarni",
        "Meera Shetty",
        "Meera Das",
        "Neel Sharma",
        "Neel Rao",
        "Neel Nair",
        "Neel Iyer",
        "Neel Reddy",
        "Neel Mehta",
        "Neel Patel",
        "Neel Kulkarni",
        "Neel Shetty",
        "Neel Das",
        "Nisha Sharma",
        "Nisha Rao",
        "Nisha Nair",
        "Nisha Iyer",
        "Nisha Reddy",
        "Nisha Mehta",
        "Nisha Patel",
        "Nisha Kulkarni",
        "Nisha Shetty",
        "Nisha Das",
        "Pranav Sharma",
        "Pranav Rao",
        "Pranav Nair",
        "Pranav Iyer",
        "Pranav Reddy",
        "Pranav Mehta",
        "Pranav Patel",
        "Pranav Kulkarni",
        "Pranav Shetty",
        "Pranav Das",
        "Rhea Sharma",
        "Rhea Rao",
        "Rhea Nair",
        "Rhea Iyer",
        "Rhea Reddy",
        "Rhea Mehta",
        "Rhea Patel",
        "Rhea Kulkarni",
        "Rhea Shetty",
        "Rhea Das",
        "Rohan Sharma",
        "Rohan Rao",
        "Rohan Nair",
        "Rohan Iyer",
        "Rohan Reddy",
        "Rohan Mehta",
        "Rohan Patel",
        "Rohan Kulkarni",
        "Rohan Shetty",
        "Rohan Das",
        "Saanvi Sharma",
        "Saanvi Rao",
        "Saanvi Nair",
        "Saanvi Iyer",
        "Saanvi Reddy",
        "Saanvi Mehta",
        "Saanvi Patel",
        "Saanvi Kulkarni",
        "Saanvi Shetty",
        "Saanvi Das"
    ]
    for index in range(1, 51):
            team_id = f"TEAM-{index:02d}"
            room = f"{101 + index - 1}" if index <= 35 else f"{201 + index - 36}"
            participants = [
                {
                    "id": f"T{index:02d}-P{person:02d}",
                    "name": participant_names[(index - 1) * 4 + person - 1],
                    "phone": None,
                    "status": "unchecked",
                    "checked_in_at": None,
                }
                for person in range(1, 5)
            ]
            team = {
                "id": team_id,
                "name": team_names[index - 1],
                "lead_name": participants[0]["name"],
                "lead_phone": None,
                "room": room,
                "presentation_at": None,
                "participants": participants,
                "attendance_status": "unchecked",
                "source": "synthetic_seed",
            }
            _save(db, "event_teams", "id", team_id, team)
            teams_seeded += 1
            participants_seeded += len(participants)

        for floor in (1, 2):
            for room_number in range(floor * 100 + 1, floor * 100 + 36):
                number = str(room_number)
                team_index = room_number - 100 if floor == 1 else 35 + room_number - 200
                team_id = f"TEAM-{team_index:02d}" if team_index <= 50 else None
                room_data = {
                    "room_number": number,
                    "floor": floor,
                    "status": "assigned" if team_id else "available",
                    "team_id": team_id,
                }
                _save(db, "event_setup_rooms", "room_number", number, room_data)
                rooms_seeded += 1

        for index in range(1, 11):
            judge_id = f"JUDGE-{index:02d}"
            judge = {
                "id": judge_id,
                "name": f"Judge {index:02d}",
                "email": None,
                "phone": None,
                "assigned_room": None,
                "check_in_status": "unchecked",
                "checked_in_at": None,
            }
            _save(db, "event_setup_judges", "judge_id", judge_id, judge)
            judges_seeded += 1

        for index in range(1, 11):
            contact_id = f"ORGANIZER-{index:02d}"
            contact = {
                "id": contact_id,
                "name": f"Organizer {index:02d}",
                "role": "To be assigned",
                "phone": None,
                "email": None,
            }
            _save(db, "event_setup_contacts", "contact_id", contact_id, contact)
            contacts_seeded += 1

        config = {
            "timezone": "Asia/Kolkata",
            "event_start_date": None,
            "milestones": DEFAULT_MILESTONES,
        }
        db.execute(
            "INSERT INTO event_setup_config(config_id, data) VALUES('default', ?) "
            "ON CONFLICT(config_id) DO NOTHING",
            (json.dumps(config),),
        )
    return {
        "success": True,
        "teams": teams_seeded,
        "participants": participants_seeded,
        "rooms": rooms_seeded,
        "judges": judges_seeded,
        "organizer_contacts": contacts_seeded,
        "mode": "synthetic_seed",
    }


def _read_all(table: str, order_by: str) -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute(f"SELECT data FROM {table} ORDER BY {order_by}").fetchall()
    return [json.loads(row["data"]) for row in rows]


def get_config() -> dict[str, Any]:
    with connect() as db:
        row = db.execute(
            "SELECT data FROM event_setup_config WHERE config_id='default'"
        ).fetchone()
    if row is None:
        return {
            "timezone": "Asia/Kolkata",
            "event_start_date": None,
            "milestones": DEFAULT_MILESTONES,
        }
    return json.loads(row["data"])


class EventConfigUpdate(BaseModel):
    event_start_date: str | None = None
    milestones: list[dict[str, Any]] = Field(min_length=1, max_length=40)


@router.post("/seed")
def seed_event_foundation() -> dict[str, int | str]:
    return seed_foundation()


@router.get("/summary")
def foundation_summary() -> dict[str, Any]:
    return {
        "config": get_config(),
        "teams": len(_read_all("event_teams", "id")),
        "rooms": len(_read_all("event_setup_rooms", "room_number")),
        "judges": len(_read_all("event_setup_judges", "judge_id")),
        "organizer_contacts": len(_read_all("event_setup_contacts", "contact_id")),
    }


@router.put("/config")
def update_event_config(data: EventConfigUpdate) -> dict[str, Any]:
    if data.event_start_date:
        import re
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data.event_start_date):
            raise HTTPException(422, "event_start_date must use YYYY-MM-DD")
    seen: set[str] = set()
    for item in data.milestones:
        milestone_id = str(item.get("id", "")).strip()
        time_value = str(item.get("time", ""))
        if not milestone_id or milestone_id in seen:
            raise HTTPException(422, "Milestone IDs must be present and unique")
        if item.get("day") not in (1, 2) or not __import__("re").fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time_value):
            raise HTTPException(422, "Milestones require day 1 or 2 and a valid HH:MM time")
        seen.add(milestone_id)
    config = {
        "timezone": "Asia/Kolkata",
        "event_start_date": data.event_start_date,
        "milestones": data.milestones,
    }
    init_db()
    with connect() as db:
        db.execute(
            "INSERT INTO event_setup_config(config_id,data) VALUES('default',?) "
            "ON CONFLICT(config_id) DO UPDATE SET data=excluded.data",
            (json.dumps(config),),
        )
    return config


@router.get("/rooms")
def list_rooms() -> list[dict[str, Any]]:
    return _read_all("event_setup_rooms", "CAST(room_number AS INTEGER)")


@router.get("/judges")
def list_judges() -> list[dict[str, Any]]:
    return _read_all("event_setup_judges", "judge_id")


@router.get("/contacts")
def list_contacts() -> list[dict[str, Any]]:
    return _read_all("event_setup_contacts", "contact_id")
