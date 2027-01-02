from datetime import datetime, timedelta, timezone
import json

from app import event_intelligence, event_setup, event_watcher


def test_watcher_creates_deduplicated_attendance_and_judge_alerts(tmp_path, monkeypatch):
    database_path = tmp_path / "watcher-alerts.db"
    monkeypatch.setattr(event_setup, "DB_PATH", database_path)
    monkeypatch.setattr(event_intelligence, "DB_PATH", database_path)
    event_intelligence.init_db()
    event_setup.seed_foundation()

    config = event_setup.get_config()
    config["event_start_date"] = "2026-12-31"
    event_setup.update_event_config(event_setup.EventConfigUpdate(
        event_start_date="2026-12-31",
        milestones=config["milestones"],
    ))

    scan_time = datetime(2027, 1, 1, 4, 0, tzinfo=timezone.utc)
    event_watcher.scan_once(scan_time)
    event_watcher.scan_once(scan_time)

    with event_setup.connect() as db:
        count = db.execute("SELECT COUNT(*) AS total FROM event_notifications").fetchone()["total"]
        attendance_count = db.execute(
            "SELECT COUNT(*) AS total FROM event_notifications WHERE dedupe_key LIKE 'attendance-unverified:%'"
        ).fetchone()["total"]
        judge_count = db.execute(
            "SELECT COUNT(*) AS total FROM event_notifications WHERE dedupe_key LIKE 'judge-checkin-overdue:%'"
        ).fetchone()["total"]
    assert count == 210
    assert attendance_count == 200
    assert judge_count == 10

    # A volunteer verification resolves the existing alert; it does not create a second one.
    with event_setup.connect() as db:
        row = db.execute(
            "SELECT data FROM event_teams WHERE id='TEAM-01'"
        ).fetchone()
        team = json.loads(row["data"])
        team["participants"][0]["status"] = "present"
        db.execute(
            "UPDATE event_teams SET data=? WHERE id='TEAM-01'",
            (json.dumps(team),),
        )
        judge_row = db.execute(
            "SELECT data FROM event_setup_judges WHERE judge_id='J01'"
        ).fetchone()
        judge = json.loads(judge_row["data"])
        judge["check_in_status"] = "present"
        event_setup._save(db, "event_setup_judges", "judge_id", "J01", judge)

    event_watcher.scan_once(scan_time + timedelta(minutes=1))
    with event_setup.connect() as db:
        participant_alert = json.loads(db.execute(
            "SELECT data FROM event_notifications WHERE dedupe_key=?",
            ("attendance-unverified:checkin-closes:TEAM-01:T01-P01",),
        ).fetchone()["data"])
        judge_alert = json.loads(db.execute(
            "SELECT data FROM event_notifications WHERE dedupe_key=?",
            ("judge-checkin-overdue:judging-starts:J01",),
        ).fetchone()["data"])
    assert participant_alert["status"] == "resolved"
    assert judge_alert["status"] == "resolved"


def test_watcher_room_notification_attempt_is_persistent_and_not_duplicated(tmp_path, monkeypatch):
    database_path = tmp_path / "watcher-room.db"
    monkeypatch.setattr(event_setup, "DB_PATH", database_path)
    monkeypatch.setattr(event_intelligence, "DB_PATH", database_path)
    event_intelligence.init_db()
    event_setup.seed_foundation()

    change = event_intelligence.create_room_change(event_intelligence.RoomChangeCreate(
        old_room="101",
        new_room="216",
        affected_team_ids=["TEAM-01"],
    ))
    dispatch = change["dispatches"][0]
    created = (datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat()
    change["dispatches"][0]["created_at"] = created
    event_intelligence.put("event_room_changes", change["id"], change)

    event_watcher.scan_once()
    event_watcher.scan_once()

    saved = event_intelligence.get_row("event_room_changes", change["id"])["dispatches"][0]
    assert len(saved["notification_attempts"]) == 1
    assert saved["notification_attempts"][0]["mode"] == "simulation"
    assert saved["notification_attempts"][0]["recipient_name"] == "Aarav Iyer"
    assert saved["next_attempt_at"]
    assert event_setup.list_event_notifications(limit=200, offset=0)[0]["kind"] == "room_notification_attempt"


def test_organizer_acknowledgement_persists_until_alert_is_resolved(tmp_path, monkeypatch):
    database_path = tmp_path / "watcher-acknowledgement.db"
    monkeypatch.setattr(event_setup, "DB_PATH", database_path)
    event_setup.init_db()

    created = event_setup.upsert_event_notification(
        "test:attendance:TEAM-01:T01-P01",
        kind="attendance_unverified",
        title="Attendance needs verification",
        message="Verify participant attendance.",
        entity_id="T01-P01",
        entity_type="participant",
        team_name="ByteForce",
        status="open",
        severity="warning",
    )
    acknowledged = event_setup.acknowledge_event_notification(created["id"])
    assert acknowledged["status"] == "acknowledged"
    assert acknowledged["acknowledged_at"]
    assert acknowledged["timeline"][-1]["event"] == "notification_acknowledged"

    rescanned = event_setup.upsert_event_notification(
        "test:attendance:TEAM-01:T01-P01",
        kind="attendance_unverified",
        title="Attendance needs verification",
        message="Verify participant attendance.",
        entity_id="T01-P01",
        entity_type="participant",
        team_name="ByteForce",
        status="open",
        severity="warning",
    )
    assert rescanned["status"] == "acknowledged"

    resolved = event_setup.upsert_event_notification(
        "test:attendance:TEAM-01:T01-P01",
        kind="attendance_unverified",
        title="Attendance needs verification",
        message="Verify participant attendance.",
        entity_id="T01-P01",
        entity_type="participant",
        team_name="ByteForce",
        status="resolved",
        severity="warning",
    )
    assert resolved["status"] == "resolved"

def test_watcher_creates_one_judge_hospitality_reminder_per_twenty_minute_window(tmp_path, monkeypatch):
    database_path = tmp_path / "watcher-hospitality-reminders.db"
    monkeypatch.setattr(event_setup, "DB_PATH", database_path)
    monkeypatch.setattr(event_intelligence, "DB_PATH", database_path)
    event_intelligence.init_db()
    event_setup.seed_foundation()

    created_at = datetime(2027, 1, 2, 8, 0, tzinfo=timezone.utc).isoformat()
    with event_setup.connect() as db:
        request = {
            "id": "HOSP-REMINDER-TEST",
            "requester_type": "judge",
            "requester_id": "J01",
            "requester_name": "Judge Example",
            "category": "juice",
            "status": "pending",
            "created_at": created_at,
        }
        event_setup._save(db, "event_hospitality_requests", "request_id", request["id"], request)

    event_watcher.scan_once(datetime(2027, 1, 2, 8, 19, tzinfo=timezone.utc))
    assert not [
        item for item in event_setup.list_event_notifications(limit=200, offset=0)
        if item.get("kind") == "hospitality_judge_reminder"
    ]

    event_watcher.scan_once(datetime(2027, 1, 2, 8, 21, tzinfo=timezone.utc))
    event_watcher.scan_once(datetime(2027, 1, 2, 8, 22, tzinfo=timezone.utc))
    reminders = [
        item for item in event_setup.list_event_notifications(limit=200, offset=0)
        if item.get("kind") == "hospitality_judge_reminder"
    ]
    assert len(reminders) == 1

    event_watcher.scan_once(datetime(2027, 1, 2, 8, 41, tzinfo=timezone.utc))
    reminders = [
        item for item in event_setup.list_event_notifications(limit=200, offset=0)
        if item.get("kind") == "hospitality_judge_reminder"
    ]
    assert len(reminders) == 2

def _save_judge_hospitality_request(request_id, status="pending"):
    request = {
        "id": request_id,
        "requester_type": "judge",
        "requester_id": "J01",
        "requester_name": "Judge Example",
        "category": "juice",
        "status": status,
        "created_at": datetime(2027, 1, 2, 8, 0, tzinfo=timezone.utc).isoformat(),
    }
    with event_setup.connect() as db:
        event_setup._save(db, "event_hospitality_requests", "request_id", request_id, request)
    return request


def test_hospitality_reminder_is_not_rewritten_within_same_window(tmp_path, monkeypatch):
    database_path = tmp_path / "watcher-reminder-idempotency.db"
    monkeypatch.setattr(event_setup, "DB_PATH", database_path)
    monkeypatch.setattr(event_intelligence, "DB_PATH", database_path)
    event_intelligence.init_db()
    event_setup.seed_foundation()
    _save_judge_hospitality_request("HOSP-IDEMPOTENT")

    original_upsert = event_setup.upsert_event_notification
    writes = []

    def count_upsert(*args, **kwargs):
        writes.append(args[0])
        return original_upsert(*args, **kwargs)

    monkeypatch.setattr(event_setup, "upsert_event_notification", count_upsert)
    event_watcher._scan_hospitality_reminders(datetime(2027, 1, 2, 8, 21, tzinfo=timezone.utc))
    event_watcher._scan_hospitality_reminders(datetime(2027, 1, 2, 8, 22, tzinfo=timezone.utc))

    assert writes == ["hospitality-reminder:HOSP-IDEMPOTENT:1"]


def test_hospitality_reminders_resolve_when_request_is_completed(tmp_path, monkeypatch):
    database_path = tmp_path / "watcher-reminder-resolution.db"
    monkeypatch.setattr(event_setup, "DB_PATH", database_path)
    monkeypatch.setattr(event_intelligence, "DB_PATH", database_path)
    event_intelligence.init_db()
    event_setup.seed_foundation()
    request = _save_judge_hospitality_request("HOSP-RESOLVE")

    event_watcher._scan_hospitality_reminders(datetime(2027, 1, 2, 8, 21, tzinfo=timezone.utc))
    with event_setup.connect() as db:
        request["status"] = "fulfilled"
        event_setup._save(db, "event_hospitality_requests", "request_id", request["id"], request)

    event_watcher._scan_hospitality_reminders(datetime(2027, 1, 2, 8, 22, tzinfo=timezone.utc))
    reminders = [
        item for item in event_setup.list_event_notifications(limit=200, offset=0)
        if item.get("entity_id") == "HOSP-RESOLVE"
    ]
    assert len(reminders) == 1
    assert reminders[0]["status"] == "resolved"
    assert reminders[0]["timeline"][-1]["event"] == "notification_resolved"


def test_hospitality_reminders_run_even_when_an_earlier_watcher_scan_fails(tmp_path, monkeypatch):
    database_path = tmp_path / "watcher-independent-scans.db"
    monkeypatch.setattr(event_setup, "DB_PATH", database_path)
    monkeypatch.setattr(event_intelligence, "DB_PATH", database_path)
    event_intelligence.init_db()
    event_setup.seed_foundation()
    _save_judge_hospitality_request("HOSP-INDEPENDENT")

    def fail_attendance(_instant):
        raise ValueError("malformed attendance fixture")

    monkeypatch.setattr(event_watcher, "_scan_attendance", fail_attendance)
    monkeypatch.setattr(event_watcher, "_scan_room_notifications", lambda _instant: None)
    event_watcher.scan_once(datetime(2027, 1, 2, 8, 21, tzinfo=timezone.utc))

    reminders = [
        item for item in event_setup.list_event_notifications(limit=200, offset=0)
        if item.get("entity_id") == "HOSP-INDEPENDENT"
    ]
    assert len(reminders) == 1
    assert reminders[0]["status"] == "open"

