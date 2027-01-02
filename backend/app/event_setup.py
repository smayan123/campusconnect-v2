"""Event foundation: configurable schedule, synthetic teams, rooms, judges and contacts.

Seed data is deliberately synthetic. It contains no real participant contact details
and never marks a participant present or missing by default.
"""
from __future__ import annotations

import json
import hashlib
import secrets
import os
import sqlite3
from pathlib import Path
from typing import Any, Literal
from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException

from app import event_intelligence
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
        CREATE TABLE IF NOT EXISTS event_judge_checkin_links (
            judge_id TEXT PRIMARY KEY,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            submitted_at TEXT,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS event_setup_contacts (
            contact_id TEXT PRIMARY KEY,
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_setup_volunteers (
            volunteer_id TEXT PRIMARY KEY,
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_hospitality_requests (
            request_id TEXT PRIMARY KEY,
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_notifications (
            notification_id TEXT PRIMARY KEY,
            dedupe_key TEXT NOT NULL UNIQUE,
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
        "Aarav Iyer",
        "Aadhya Menon",
        "Aditya Pillai",
        "Ananya Reddy",
        "Arjun Bhat",
        "Avni Ghosh",
        "Dev Mehta",
        "Diya Kapoor",
        "Ishaan Chandra",
        "Ishita Patel",
        "Kabir Joshi",
        "Kavya Sharma",
        "Krish Kulkarni",
        "Meera Verma",
        "Neel Rao",
        "Nisha Shetty",
        "Pranav Mishra",
        "Rhea Nair",
        "Rohan Das",
        "Saanvi Gupta",
        "Vihaan Iyer",
        "Tara Menon",
        "Reyansh Pillai",
        "Myra Reddy",
        "Vivaan Bhat",
        "Anika Ghosh",
        "Atharv Mehta",
        "Ira Kapoor",
        "Dhruv Chandra",
        "Kiara Patel",
        "Ayaan Joshi",
        "Navya Sharma",
        "Advait Kulkarni",
        "Siya Verma",
        "Ritvik Rao",
        "Mira Shetty",
        "Shaurya Mishra",
        "Aisha Nair",
        "Yash Das",
        "Tanvi Gupta",
        "Om Iyer",
        "Suhana Menon",
        "Kian Pillai",
        "Veda Reddy",
        "Arnav Bhat",
        "Pihu Ghosh",
        "Samarth Mehta",
        "Aarohi Kapoor",
        "Neil Chandra",
        "Zoya Patel",
        "Vedant Joshi",
        "Ishani Sharma",
        "Parth Kulkarni",
        "Sia Verma",
        "Rudra Rao",
        "Amaira Shetty",
        "Laksh Mishra",
        "Trisha Nair",
        "Eshan Das",
        "Ritika Gupta",
        "Nikhil Iyer",
        "Manya Menon",
        "Harsh Pillai",
        "Anvi Reddy",
        "Siddharth Bhat",
        "Aditi Ghosh",
        "Varun Mehta",
        "Jiya Kapoor",
        "Kartik Chandra",
        "Sakshi Patel",
        "Manav Joshi",
        "Nandini Sharma",
        "Raghav Kulkarni",
        "Prisha Verma",
        "Tejas Rao",
        "Ishika Shetty",
        "Kunal Mishra",
        "Aanya Nair",
        "Aryan Das",
        "Kriti Gupta",
        "Devansh Iyer",
        "Rashi Menon",
        "Madhav Pillai",
        "Apoorva Reddy",
        "Samar Bhat",
        "Lavanya Ghosh",
        "Rishabh Mehta",
        "Sana Kapoor",
        "Ansh Chandra",
        "Meher Patel",
        "Sahil Joshi",
        "Nitya Sharma",
        "Vikram Kulkarni",
        "Keshav Verma",
        "Riya Rao",
        "Abhinav Shetty",
        "Aarika Mishra",
        "Shiv Nair",
        "Kashvi Das",
        "Tanish Gupta",
        "Srishti Iyer",
        "Anirudh Menon",
        "Mitali Pillai",
        "Parthiv Reddy",
        "Naina Bhat",
        "Gautam Ghosh",
        "Ayesha Mehta",
        "Jay Kapoor",
        "Vanya Chandra",
        "Akhil Patel",
        "Shreya Joshi",
        "Ronav Sharma",
        "Ritesh Kulkarni",
        "Aaradhya Verma",
        "Naveen Rao",
        "Mihir Shetty",
        "Suhani Mishra",
        "Rajat Nair",
        "Pranita Das",
        "Aman Gupta",
        "Esha Iyer",
        "Siddhant Menon",
        "Riddhi Pillai",
        "Anushka Reddy",
        "Arya Bhat",
        "Moksha Ghosh",
        "Abeer Mehta",
        "Niharika Kapoor",
        "Kush Chandra",
        "Sanjana Patel",
        "Rehan Joshi",
        "Aarushi Sharma",
        "Yuvan Kulkarni",
        "Anmol Verma",
        "Armaan Rao",
        "Tanya Shetty",
        "Nirav Mishra",
        "Rudransh Nair",
        "Mahi Das",
        "Aarush Gupta",
        "Shanaya Iyer",
        "Hriday Menon",
        "Pratham Pillai",
        "Kairav Reddy",
        "Nakul Bhat",
        "Aarna Ghosh",
        "Ivaan Mehta",
        "Sakina Kapoor",
        "Aviral Chandra",
        "Niyati Patel",
        "Aayush Joshi",
        "Anaya Sharma",
        "Shaunak Kulkarni",
        "Roshni Verma",
        "Tushar Rao",
        "Ameera Shetty",
        "Shaan Mishra",
        "Karan Nair",
        "Nyla Das",
        "Darsh Gupta",
        "Aashi Iyer",
        "Ishan Menon",
        "Viren Pillai",
        "Saira Reddy",
        "Adit Bhat",
        "Rishit Ghosh",
        "Aarvi Mehta",
        "Kiaan Kapoor",
        "Rachit Chandra",
        "Sumeet Patel",
        "Naman Joshi",
        "Aaryan Sharma",
        "Bhavya Kulkarni",
        "Chirag Verma",
        "Dhanush Rao",
        "Ekansh Shetty",
        "Farhan Mishra",
        "Gaurav Nair",
        "Hitesh Das",
        "Jai Gupta",
        "Karthik Iyer",
        "Lakshay Menon",
        "Mayank Pillai",
        "Nishant Reddy",
        "Ojas Bhat",
        "Pratyush Ghosh",
        "Qasim Mehta",
        "Rahul Kapoor",
        "Sarthak Chandra",
        "Tanmay Patel",
        "Uday Joshi",
        "Vaibhav Sharma",
        "Yatin Kulkarni",
        "Zain Verma",
        "Abhay Rao",
        "Bhargav Shetty",
        "Chetan Mishra",
        "Deepak Nair",
        "Eklavya Das",
        "Faisal Gupta"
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
        if db.execute("SELECT 1 FROM event_teams WHERE id=?", (team_id,)).fetchone() is None:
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
            if db.execute("SELECT 1 FROM event_setup_rooms WHERE room_number=?", (number,)).fetchone() is None:
                _save(db, "event_setup_rooms", "room_number", number, room_data)
            rooms_seeded += 1

    judge_roster = [
        ("Khozema Shipchandler", "Twilio", "Chief Executive Officer"),
        ("Satya Nadella", "Microsoft", "Chairman and Chief Executive Officer"),
        ("Sundar Pichai", "Alphabet / Google", "Chief Executive Officer"),
        ("Jensen Huang", "NVIDIA", "Founder and Chief Executive Officer"),
        ("Mark Zuckerberg", "Meta", "Founder, Chairman and Chief Executive Officer"),
        ("Sam Altman", "OpenAI", "Co-founder and Chief Executive Officer"),
        ("Andy Jassy", "Amazon", "President and Chief Executive Officer"),
        ("Elon Musk", "Tesla", "Chief Executive Officer"),
        ("Lisa Su", "AMD", "Chair and Chief Executive Officer"),
        ("John Ternus", "Apple", "Chief Executive Officer"),
    ]
    # Migrate the original JUDGE-01..JUDGE-10 placeholders to compact J01..J10 IDs.
    for index, (name, company, title) in enumerate(judge_roster, start=1):
        old_id = f"JUDGE-{index:02d}"
        judge_id = f"J{index:02d}"
        old_row = db.execute(
            "SELECT data FROM event_setup_judges WHERE judge_id=?", (old_id,)
        ).fetchone()
        new_row = db.execute(
            "SELECT data FROM event_setup_judges WHERE judge_id=?", (judge_id,)
        ).fetchone()
        if old_row is not None and new_row is None:
            migrated = json.loads(old_row["data"])
            if migrated.get("name") in {f"Judge {index:02d}", f"Judge {index}"}:
                migrated["name"] = name
            migrated.update({"id": judge_id, "company": company, "title": title})
            _save(db, "event_setup_judges", "judge_id", judge_id, migrated)
            db.execute("DELETE FROM event_setup_judges WHERE judge_id=?", (old_id,))
            for table, key_column in (("event_incidents", "id"), ("event_hospitality_requests", "request_id")):
                exists = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()
                if exists:
                    for record in db.execute(f"SELECT {key_column}, data FROM {table}").fetchall():
                        payload = json.loads(record["data"])
                        changed = False
                        for field in ("judge_id", "requester_id"):
                            if payload.get(field) == old_id:
                                payload[field] = judge_id
                                changed = True
                        if changed:
                            db.execute(
                                f"UPDATE {table} SET data=? WHERE {key_column}=?",
                                (json.dumps(payload), record[key_column]),
                            )
        elif new_row is None:
            judge = {
                "id": judge_id, "name": name, "company": company, "title": title,
                "email": None, "phone": None, "assigned_room": None,
                "check_in_status": "unchecked", "checked_in_at": None,
            }
            _save(db, "event_setup_judges", "judge_id", judge_id, judge)
        else:
            judge = json.loads(new_row["data"])
            if judge.get("name") in {f"Judge {index:02d}", f"Judge {index}"}:
                judge["name"] = name
            judge.update({"id": judge_id, "company": company, "title": title})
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
        if db.execute("SELECT 1 FROM event_setup_contacts WHERE contact_id=?", (contact_id,)).fetchone() is None:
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
    judges = _read_all("event_setup_judges", "judge_id")
    with connect() as db:
        links = {
            row["judge_id"]: dict(row)
            for row in db.execute(
                "SELECT judge_id, created_at, submitted_at, note FROM event_judge_checkin_links"
            ).fetchall()
        }
    for judge in judges:
        link = links.get(judge["id"])
        judge["check_in_link_created_at"] = link["created_at"] if link else None
        judge["self_check_in_submitted_at"] = link["submitted_at"] if link else None
        judge["self_check_in_note"] = link["note"] if link else ""
    return judges


class JudgeSelfCheckIn(BaseModel):
    note: str = Field(default="", max_length=500)


public_router = APIRouter(prefix="/api/public", tags=["public judge check-in"])


def _judge_link_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@router.post("/judges/{judge_id}/check-in-link")
def create_judge_check_in_link(judge_id: str) -> dict[str, Any]:
    token = secrets.token_urlsafe(32)
    created_at = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        judge_row = db.execute(
            "SELECT data FROM event_setup_judges WHERE judge_id=?", (judge_id,)
        ).fetchone()
        if judge_row is None:
            raise HTTPException(404, "Judge not found")
        db.execute(
            """INSERT INTO event_judge_checkin_links(judge_id,token_hash,created_at,submitted_at,note)
               VALUES(?,?,?,NULL,'')
               ON CONFLICT(judge_id) DO UPDATE SET token_hash=excluded.token_hash,
                 created_at=excluded.created_at, submitted_at=NULL, note=''""",
            (judge_id, _judge_link_hash(token), created_at),
        )
        judge = json.loads(judge_row["data"])
    return {"success": True, "judge_id": judge_id, "judge_name": judge["name"],
            "token": token, "created_at": created_at}


@public_router.get("/judge-check-in/{token}")
def read_public_judge_check_in(token: str) -> dict[str, Any]:
    with connect() as db:
        row = db.execute(
            """SELECT l.submitted_at, j.data FROM event_judge_checkin_links l
               JOIN event_setup_judges j ON j.judge_id=l.judge_id WHERE l.token_hash=?""",
            (_judge_link_hash(token),),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "This judge check-in link is invalid or has been replaced.")
    judge = json.loads(row["data"])
    return {"judge_id": judge["id"], "judge_name": judge["name"],
            "company": judge.get("company", ""), "title": judge.get("title", ""),
            "submitted": bool(row["submitted_at"]), "submitted_at": row["submitted_at"]}


@public_router.post("/judge-check-in/{token}")
def submit_public_judge_check_in(token: str, data: JudgeSelfCheckIn) -> dict[str, Any]:
    submitted_at = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT l.judge_id, l.submitted_at, j.data
               FROM event_judge_checkin_links l JOIN event_setup_judges j ON j.judge_id=l.judge_id
               WHERE l.token_hash=?""",
            (_judge_link_hash(token),),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "This judge check-in link is invalid or has been replaced.")
        if row["submitted_at"]:
            raise HTTPException(409, "Your arrival has already been submitted. Please contact the event desk if you need to update it.")
        db.execute(
            "UPDATE event_judge_checkin_links SET submitted_at=?, note=? WHERE judge_id=?",
            (submitted_at, data.note.strip(), row["judge_id"]),
        )
        judge = json.loads(row["data"])
    return {"success": True, "message": "Arrival submitted. An event volunteer will verify your check-in.",
            "judge_id": judge["id"], "submitted_at": submitted_at}


class JudgeUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str | None = None
    phone: str | None = None


class JudgeCheckIn(BaseModel):
    status: Literal["present", "absent"]
    verifier: str = Field(min_length=1, max_length=120)


@router.put("/judges/{judge_id}")
def update_judge(judge_id: str, data: JudgeUpdate) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT data FROM event_setup_judges WHERE judge_id=?", (judge_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Judge not found")
        judge = json.loads(row["data"])
        judge.update({
            "name": data.name.strip(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        if data.email is not None:
            judge["email"] = data.email.strip() or None
        if data.phone is not None:
            judge["phone"] = data.phone.strip() or None
        _save(db, "event_setup_judges", "judge_id", judge_id, judge)
    return judge


@router.post("/judges/{judge_id}/check-in")
def verify_judge_check_in(judge_id: str, data: JudgeCheckIn) -> dict[str, Any]:
    checked_at = datetime.now(timezone.utc).isoformat()
    incident = None
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT data FROM event_setup_judges WHERE judge_id=?", (judge_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Judge not found")
        judge = json.loads(row["data"])
        # Assign a spare room only when a volunteer verifies the judge as present.
        # BEGIN IMMEDIATE serializes allocations when multiple judges check in together.
        if data.status == "present" and not judge.get("assigned_room"):
            available_rows = db.execute(
                "SELECT room_number, data FROM event_setup_rooms "
                "WHERE json_extract(data, '$.status')='available' "
                "ORDER BY CAST(room_number AS INTEGER)"
            ).fetchall()
            if not available_rows:
                raise HTTPException(409, "No judge check-in rooms are currently available")
            room_row = available_rows[0]
            room_data = json.loads(room_row["data"])
            room_data.update({
                "status": "judge_assigned",
                "judge_id": judge_id,
                "assigned_at": checked_at,
            })
            _save(db, "event_setup_rooms", "room_number", room_row["room_number"], room_data)
            judge["assigned_room"] = room_row["room_number"]
        previous = judge.get("check_in_status", "unchecked")
        judge["check_in_status"] = data.status
        judge["checked_in_at"] = checked_at if data.status == "present" else None
        judge["check_in_verified_by"] = data.verifier.strip()
        judge["check_in_verified_at"] = checked_at
        judge.setdefault("check_in_history", []).append({
            "previous_status": previous,
            "status": data.status,
            "verified_by": data.verifier.strip(),
            "at": checked_at,
        })
        if data.status == "absent":
            rows = db.execute("SELECT id,data FROM event_incidents").fetchall()
            for incident_row in rows:
                candidate = json.loads(incident_row["data"])
                if (
                    candidate.get("judge_id") == judge_id
                    and candidate.get("status") not in {"resolved", "closed"}
                ):
                    incident = candidate
                    break
            if incident is None:
                incident = {
                    "id": "INC-" + uuid.uuid4().hex[:10].upper(),
                    "team_id": None,
                    "team_name": "Judging",
                    "judge_id": judge_id,
                    "judge_name": judge["name"],
                    "kind": "judge_no_show",
                    "description": f"{judge['name']} was verified absent by {data.verifier.strip()}.",
                    "priority": 2,
                    "status": "open",
                    "created_at": checked_at,
                    "updated_at": checked_at,
                    "source": "judge_check_in_verification",
                    "timeline": [{
                        "event": "judge_no_show_incident_created",
                        "judge_id": judge_id,
                        "verified_by": data.verifier.strip(),
                        "at": checked_at,
                    }],
                }
                event_intelligence._write_json(db, "event_incidents", incident["id"], incident)
        _save(db, "event_setup_judges", "judge_id", judge_id, judge)
    return {"success": True, "judge": judge, "incident": incident}


@router.get("/contacts")
def list_contacts() -> list[dict[str, Any]]:
    return _read_all("event_setup_contacts", "contact_id")


class OrganizerContactUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role: str = Field(default="", max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254)


@router.put("/contacts/{contact_id}")
def update_contact(contact_id: str, data: OrganizerContactUpdate) -> dict[str, Any]:
    contact = {
        "id": contact_id,
        "name": data.name.strip(),
        "role": data.role.strip(),
        "phone": data.phone.strip() if data.phone else None,
        "email": data.email.strip() if data.email else None,
    }
    if not contact["name"]:
        raise HTTPException(422, "Organizer contact name is required.")
    with connect() as db:
        row = db.execute(
            "SELECT 1 FROM event_setup_contacts WHERE contact_id=?", (contact_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Organizer contact not found.")
        _save(db, "event_setup_contacts", "contact_id", contact_id, contact)
    return contact


class VolunteerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role: str = Field(default="Event volunteer", max_length=120)
    phone: str | None = Field(default=None, max_length=30)


@router.get("/volunteers")
def list_volunteers() -> list[dict[str, Any]]:
    return _read_all("event_setup_volunteers", "volunteer_id")


@router.post("/volunteers")
def create_volunteer(data: VolunteerCreate) -> dict[str, Any]:
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Volunteer name is required.")
    volunteer = {
        "id": f"VOL-{uuid.uuid4().hex[:8].upper()}",
        "name": name,
        "role": data.role.strip() or "Event volunteer",
        "phone": data.phone.strip() if data.phone else None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with connect() as db:
        _save(db, "event_setup_volunteers", "volunteer_id", volunteer["id"], volunteer)
    return volunteer


@router.delete("/volunteers/{volunteer_id}")
def delete_volunteer(volunteer_id: str) -> dict[str, Any]:
    with connect() as db:
        cursor = db.execute("DELETE FROM event_setup_volunteers WHERE volunteer_id = ?", (volunteer_id,))
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Volunteer not found.")
    return {"success": True, "id": volunteer_id}



def upsert_event_notification(
    dedupe_key: str,
    *,
    kind: str,
    title: str,
    message: str,
    entity_id: str,
    entity_type: str,
    team_name: str | None = None,
    status: str = "open",
    severity: str = "info",
) -> dict[str, Any]:
    timestamp = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT notification_id,data FROM event_notifications WHERE dedupe_key=?",
            (dedupe_key,),
        ).fetchone()
        if row is None:
            notification = {
                "id": "NTF-" + uuid.uuid4().hex[:10].upper(),
                "dedupe_key": dedupe_key,
                "kind": kind,
                "title": title,
                "message": message,
                "entity_id": entity_id,
                "entity_type": entity_type,
                "team_name": team_name,
                "status": status,
                "severity": severity,
                "created_at": timestamp,
                "updated_at": timestamp,
                "timeline": [{"event": "notification_created", "at": timestamp}],
            }
            db.execute(
                "INSERT INTO event_notifications(notification_id,dedupe_key,data) VALUES(?,?,?)",
                (notification["id"], dedupe_key, json.dumps(notification)),
            )
            return notification
        notification = json.loads(row["data"])
        previous_status = notification.get("status")
        # An organizer acknowledgement stays acknowledged while the underlying
        # condition remains active. A later scan can still resolve it.
        effective_status = (
            "acknowledged"
            if previous_status == "acknowledged" and status == "open"
            else status
        )
        notification.update({
            "title": title,
            "message": message,
            "team_name": team_name,
            "status": effective_status,
            "severity": severity,
            "updated_at": timestamp,
        })
        if previous_status != effective_status:
            notification.setdefault("timeline", []).append({
                "event": f"notification_{effective_status}",
                "at": timestamp,
            })
        db.execute(
            "UPDATE event_notifications SET data=? WHERE notification_id=?",
            (json.dumps(notification), row["notification_id"]),
        )
        return notification


@router.get("/notifications")
def list_event_notifications(
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    if limit < 1 or limit > 200 or offset < 0:
        raise HTTPException(422, "limit must be 1–200 and offset must be non-negative")
    with connect() as db:
        rows = db.execute(
            "SELECT data FROM event_notifications ORDER BY rowid DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [json.loads(row["data"]) for row in rows]


@router.post("/judges/reminders/queue")
def queue_judge_reminders() -> dict[str, Any]:
    """Queue deduplicated in-app reminders for judges not yet verified present.

    The 20-minute bucket prevents duplicate reminders from repeated requests.
    This creates in-app records only; it never sends SMS or places calls.
    """
    now_value = datetime.now(timezone.utc)
    bucket = int(now_value.timestamp() // 1200)
    timestamp = now_value.isoformat()
    queued: list[dict[str, Any]] = []
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        judges = [json.loads(row["data"]) for row in db.execute(
            "SELECT data FROM event_setup_judges ORDER BY judge_id"
        ).fetchall()]
        for judge in judges:
            if judge.get("check_in_status", "unchecked") == "present":
                continue
            judge_id = judge.get("id") or judge.get("judge_id")
            if not judge_id:
                continue
            dedupe_key = f"judge-reminder:{judge_id}:{bucket}"
            existing = db.execute(
                "SELECT notification_id FROM event_notifications WHERE dedupe_key=?",
                (dedupe_key,),
            ).fetchone()
            if existing is not None:
                continue
            notification = {
                "id": "NTF-" + uuid.uuid4().hex[:10].upper(),
                "dedupe_key": dedupe_key,
                "kind": "judge_reminder",
                "title": "Judge check-in reminder",
                "message": f"Reminder queued for {judge.get('name', judge_id)}: please complete check-in and wait for volunteer verification.",
                "entity_id": judge_id,
                "entity_type": "judge",
                "team_name": f"Judge · {judge.get('name', judge_id)}",
                "status": "open",
                "severity": "info",
                "created_at": timestamp,
                "updated_at": timestamp,
                "timeline": [{"event": "judge_reminder_queued", "at": timestamp}],
                "delivery": "in_app_simulation_only",
                "interval_minutes": 20,
            }
            db.execute(
                "INSERT INTO event_notifications(notification_id,dedupe_key,data) VALUES(?,?,?)",
                (notification["id"], dedupe_key, json.dumps(notification)),
            )
            queued.append(notification)
    return {
        "success": True,
        "queued": len(queued),
        "skipped_already_verified": sum(j.get("check_in_status") == "present" for j in judges),
        "interval_minutes": 20,
        "delivery": "in_app_simulation_only",
        "notifications": queued,
    }


@router.post("/notifications/{notification_id}/acknowledge")
def acknowledge_event_notification(notification_id: str) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT notification_id,data FROM event_notifications WHERE notification_id=?",
            (notification_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Notification not found")
        notification = json.loads(row["data"])
        if notification.get("status") == "resolved":
            raise HTTPException(409, "Resolved notifications cannot be acknowledged")
        if notification.get("status") != "acknowledged":
            timestamp = datetime.now(timezone.utc).isoformat()
            notification["status"] = "acknowledged"
            notification["acknowledged_at"] = timestamp
            notification["updated_at"] = timestamp
            notification.setdefault("timeline", []).append({
                "event": "notification_acknowledged",
                "at": timestamp,
            })
            db.execute(
                "UPDATE event_notifications SET data=? WHERE notification_id=?",
                (json.dumps(notification), row["notification_id"]),
            )
    return notification


class HospitalityRequestCreate(BaseModel):
    requester_type: Literal["judge", "participant"]
    requester_id: str = Field(min_length=1, max_length=80)
    team_id: str | None = None
    category: Literal["water", "juice", "food", "lunch", "snack", "other"]
    item: str = Field(min_length=1, max_length=120)
    quantity: int = Field(default=1, ge=1, le=100)
    note: str = Field(default="", max_length=500)


class HospitalityDecision(BaseModel):
    status: Literal["approved", "rejected"]
    organizer: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)


class HospitalityFulfillment(BaseModel):
    fulfilled_by: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)


@router.get("/hospitality/requests")
def list_hospitality_requests() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute(
            "SELECT data FROM event_hospitality_requests ORDER BY rowid DESC"
        ).fetchall()
    return [json.loads(row["data"]) for row in rows]


@router.post("/hospitality/requests")
def create_hospitality_request(data: HospitalityRequestCreate) -> dict[str, Any]:
    requester_name = ""
    team_name = None
    if data.requester_type == "judge":
        with connect() as db:
            row = db.execute(
                "SELECT data FROM event_setup_judges WHERE judge_id=?",
                (data.requester_id,),
            ).fetchone()
        if row is None:
            raise HTTPException(404, "Judge not found")
        requester_name = json.loads(row["data"])["name"]
        if data.team_id:
            raise HTTPException(422, "Judge requests must not include a team_id")
    else:
        if not data.team_id:
            raise HTTPException(422, "Participant requests require a team_id")
        with connect() as db:
            row = db.execute(
                "SELECT data FROM event_teams WHERE id=?", (data.team_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(404, "Team not found")
        team = json.loads(row["data"])
        participant = next(
            (person for person in team.get("participants", []) if person.get("id") == data.requester_id),
            None,
        )
        if participant is None:
            raise HTTPException(404, "Participant not found in selected team")
        requester_name = participant["name"]
        team_name = team["name"]

    created = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        existing_rows = db.execute(
            """
            SELECT data FROM event_hospitality_requests
            WHERE json_extract(data, '$.requester_type')=?
              AND json_extract(data, '$.requester_id')=?
              AND json_extract(data, '$.category')=?
              AND json_extract(data, '$.status') IN ('pending', 'approved')
            """,
            (data.requester_type, data.requester_id, data.category),
        ).fetchall()
        duplicate = next((
            request for request in (json.loads(row["data"]) for row in existing_rows)
            if str(request.get("item", "")).strip().casefold() == data.item.strip().casefold()
        ), None)
        if duplicate:
            raise HTTPException(
                409,
                f"An active hospitality request already exists ({duplicate['id']})",
            )
        request = {
            "id": "HOSP-" + uuid.uuid4().hex[:10].upper(),
            **data.model_dump(),
            "requester_name": requester_name,
            "team_name": team_name,
            "status": "pending",
            "created_at": created,
            "updated_at": created,
            "timeline": [{"event": "request_created", "at": created}],
        }
        _save(db, "event_hospitality_requests", "request_id", request["id"], request)
    return request


@router.post("/hospitality/requests/{request_id}/decision")
def decide_hospitality_request(
    request_id: str,
    data: HospitalityDecision,
) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT data FROM event_hospitality_requests WHERE request_id=?",
            (request_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Hospitality request not found")
        request = json.loads(row["data"])
        if request["status"] != "pending":
            raise HTTPException(409, "Only pending requests can be approved or rejected")
        decided_at = datetime.now(timezone.utc).isoformat()
        request["status"] = data.status
        request["decided_by"] = data.organizer.strip()
        request["decision_note"] = data.note.strip()
        request["decided_at"] = decided_at
        request["updated_at"] = decided_at
        request.setdefault("timeline", []).append({
            "event": f"request_{data.status}",
            "by": data.organizer.strip(),
            "note": data.note.strip(),
            "at": decided_at,
        })
        _save(db, "event_hospitality_requests", "request_id", request_id, request)
    return request


@router.post("/hospitality/requests/{request_id}/fulfill")
def fulfill_hospitality_request(
    request_id: str,
    data: HospitalityFulfillment,
) -> dict[str, Any]:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT data FROM event_hospitality_requests WHERE request_id=?",
            (request_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Hospitality request not found")
        request = json.loads(row["data"])
        if request["status"] != "approved":
            raise HTTPException(409, "Only approved requests can be marked fulfilled")
        fulfilled_at = datetime.now(timezone.utc).isoformat()
        request["status"] = "fulfilled"
        request["fulfilled_by"] = data.fulfilled_by.strip()
        request["fulfillment_note"] = data.note.strip()
        request["fulfilled_at"] = fulfilled_at
        request["updated_at"] = fulfilled_at
        request.setdefault("timeline", []).append({
            "event": "request_fulfilled",
            "by": data.fulfilled_by.strip(),
            "note": data.note.strip(),
            "at": fulfilled_at,
        })
        _save(db, "event_hospitality_requests", "request_id", request_id, request)
    return request
