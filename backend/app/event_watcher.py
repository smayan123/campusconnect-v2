"""Persistent, idempotent event monitoring for CampusConnect.

The watcher creates in-app alerts and simulated room-notification attempts only.
It never sends a real phone call or SMS.
"""
from __future__ import annotations

import asyncio
import logging
import os
import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app import event_intelligence, event_setup

logger = logging.getLogger("campusconnect.event_watcher")
IST = ZoneInfo("Asia/Kolkata")


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _milestone_target(start_date: str, milestone: dict) -> datetime | None:
    try:
        start = date.fromisoformat(start_date)
        day = int(milestone["day"])
        hour, minute = (int(part) for part in str(milestone["time"]).split(":"))
        target_date = start + timedelta(days=day - 1)
        return datetime.combine(
            target_date,
            time(hour=hour, minute=minute),
            tzinfo=IST,
        ).astimezone(timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _resolve_if_exists(dedupe_key: str, **fields) -> None:
    with event_setup.connect() as db:
        row = db.execute(
            "SELECT 1 FROM event_notifications WHERE dedupe_key=?",
            (dedupe_key,),
        ).fetchone()
    if row:
        event_setup.upsert_event_notification(
            dedupe_key,
            **fields,
            status="resolved",
        )


def _scan_attendance(current_time: datetime) -> None:
    config = event_setup.get_config()
    start_date = config.get("event_start_date")
    if not start_date:
        return
    milestones = {item.get("id"): item for item in config.get("milestones", [])}

    checkin_close = milestones.get("checkin-closes")
    checkin_target = _milestone_target(start_date, checkin_close) if checkin_close else None
    if checkin_target and current_time >= checkin_target:
        for team in event_setup._read_all("event_teams", "id"):
            for participant in team.get("participants", []):
                key = f"attendance-unverified:{checkin_close['id']}:{team['id']}:{participant['id']}"
                fields = {
                    "kind": "attendance_unverified",
                    "title": "Participant attendance needs verification",
                    "message": (
                        f"{participant['name']} in {team['name']} is still unchecked "
                        "after team check-in closed. Verify their attendance; no absence is assumed."
                    ),
                    "entity_id": participant["id"],
                    "entity_type": "participant",
                    "team_name": team["name"],
                    "severity": "warning",
                }
                if participant.get("status", "unchecked") == "unchecked":
                    event_setup.upsert_event_notification(key, **fields, status="open")
                else:
                    _resolve_if_exists(key, **fields)

    judging_start = milestones.get("judging-starts")
    judging_target = _milestone_target(start_date, judging_start) if judging_start else None
    if judging_target and current_time >= judging_target + timedelta(minutes=15):
        for judge in event_setup._read_all("event_setup_judges", "judge_id"):
            key = f"judge-checkin-overdue:{judging_start['id']}:{judge['id']}"
            fields = {
                "kind": "judge_checkin_overdue",
                "title": "Judge check-in is overdue",
                "message": (
                    f"{judge['name']} has not been verified present 15 minutes after "
                    "judging began. Confirm their status with a volunteer."
                ),
                "entity_id": judge["id"],
                "entity_type": "judge",
                "team_name": "Judging",
                "severity": "warning",
            }
            if judge.get("check_in_status", "unchecked") == "unchecked":
                event_setup.upsert_event_notification(key, **fields, status="open")
            else:
                _resolve_if_exists(key, **fields)


def _scan_room_notifications(current_time: datetime) -> None:
    changes = event_intelligence.all_rows("event_room_changes")
    for change in changes:
        for dispatch in change.get("dispatches", []):
            if dispatch.get("status") in {"acknowledged", "unreachable"}:
                pass
            elif dispatch.get("status") == "pending":
                next_attempt = _parse_timestamp(dispatch.get("next_attempt_at"))
                if next_attempt is None:
                    created = _parse_timestamp(dispatch.get("created_at"))
                    next_attempt = created + timedelta(minutes=15) if created else None
                if next_attempt and next_attempt <= current_time:
                    result = event_intelligence.attempt_room_notification(
                        change["id"],
                        dispatch["id"],
                        event_intelligence.RoomNotificationAttempt(outcome="no_answer"),
                    )
                    dispatch = result["dispatch"]

            attempts = dispatch.get("notification_attempts", [])
            for attempt in attempts:
                key = f"room-notification-attempt:{dispatch['id']}:{attempt['attempt']}"
                event_setup.upsert_event_notification(
                    key,
                    kind="room_notification_attempt",
                    title="Room-change notification attempt",
                    message=(
                        f"Attempt {attempt['attempt']} to {attempt['recipient_name']} "
                        f"for {dispatch['team_name']}: {attempt['outcome']}."
                    ),
                    entity_id=dispatch["id"],
                    entity_type="room_notification",
                    team_name=dispatch["team_name"],
                    status="resolved" if dispatch.get("status") == "acknowledged" else "open",
                    severity="warning",
                )
            if dispatch.get("status") == "unreachable":
                event_setup.upsert_event_notification(
                    f"room-notification-unreachable:{dispatch['id']}",
                    kind="room_notification_unreachable",
                    title="Room-change notification needs follow-up",
                    message=(
                        f"No response from the lead or team members for {dispatch['team_name']}. "
                        "The room move remains pending."
                    ),
                    entity_id=dispatch["id"],
                    entity_type="room_notification",
                    team_name=dispatch["team_name"],
                    status="open",
                    severity="high",
                )


def _resolve_hospitality_reminders(request_id: str) -> None:
    """Resolve every reminder for a request once it is no longer active."""
    prefix = f"hospitality-reminder:{request_id}:"
    timestamp = datetime.now(timezone.utc).isoformat()
    with event_setup.connect() as db:
        rows = db.execute(
            "SELECT notification_id,data FROM event_notifications WHERE dedupe_key LIKE ?",
            (prefix + "%",),
        ).fetchall()
        for row in rows:
            notification = json.loads(row["data"])
            if notification.get("status") == "resolved":
                continue
            notification["status"] = "resolved"
            notification["updated_at"] = timestamp
            notification.setdefault("timeline", []).append({
                "event": "notification_resolved",
                "at": timestamp,
            })
            db.execute(
                "UPDATE event_notifications SET data=? WHERE notification_id=?",
                (json.dumps(notification), row["notification_id"]),
            )


def _scan_hospitality_reminders(current_time: datetime) -> None:
    """Create one in-app reminder per 20-minute window for active judge requests."""
    requests = event_setup.list_hospitality_requests()
    for request in requests:
        if request.get("requester_type") != "judge":
            continue
        if request.get("status") not in {"pending", "approved"}:
            _resolve_hospitality_reminders(request["id"])
            continue
        created = _parse_timestamp(request.get("created_at"))
        if created is None:
            continue
        elapsed_minutes = max(0, int((current_time - created).total_seconds() // 60))
        if elapsed_minutes < 20:
            continue
        slot = elapsed_minutes // 20
        dedupe_key = f"hospitality-reminder:{request['id']}:{slot}"
        with event_setup.connect() as db:
            already_created = db.execute(
                "SELECT 1 FROM event_notifications WHERE dedupe_key=?",
                (dedupe_key,),
            ).fetchone()
        if already_created:
            continue
        event_setup.upsert_event_notification(
            dedupe_key,
            kind="hospitality_judge_reminder",
            title="Judge hospitality request needs follow-up",
            message=(
                f"{request.get('requester_name', 'Judge')} has an active "
                f"{request.get('category', 'hospitality')} request ({request['id']}). "
                f"Please check its {request.get('status')} status."
            ),
            entity_id=request["id"],
            entity_type="hospitality_request",
            team_name="Judging",
            status="open",
            severity="info",
        )


def scan_once(current_time: datetime | None = None) -> None:
    """Run each independent event scan even if another scan encounters bad data."""
    instant = (current_time or datetime.now(timezone.utc)).astimezone(timezone.utc)
    scans = (
        ("attendance", _scan_attendance),
        ("room notifications", _scan_room_notifications),
        ("hospitality reminders", _scan_hospitality_reminders),
    )
    for scan_name, scan in scans:
        try:
            scan(instant)
        except Exception:
            logger.exception("Event watcher %s scan failed", scan_name)


async def run() -> None:
    try:
        interval = max(10, int(os.getenv("EVENT_WATCHER_INTERVAL_SECONDS", "30")))
    except (TypeError, ValueError):
        interval = 30
    # Run once at startup so overdue alerts are not delayed by the first interval.
    try:
        scan_once()
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Initial event watcher scan failed")
    while True:
        await asyncio.sleep(interval)
        try:
            scan_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Event watcher scan failed")
