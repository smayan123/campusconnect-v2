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
            "SELECT data FROM event_setup_judges WHERE judge_id='JUDGE-01'"
        ).fetchone()
        judge = json.loads(judge_row["data"])
        judge["check_in_status"] = "present"
        event_setup._save(db, "event_setup_judges", "judge_id", "JUDGE-01", judge)

    event_watcher.scan_once(scan_time + timedelta(minutes=1))
    with event_setup.connect() as db:
        participant_alert = json.loads(db.execute(
            "SELECT data FROM event_notifications WHERE dedupe_key=?",
            ("attendance-unverified:checkin-closes:TEAM-01:T01-P01",),
        ).fetchone()["data"])
        judge_alert = json.loads(db.execute(
            "SELECT data FROM event_notifications WHERE dedupe_key=?",
            ("judge-checkin-overdue:judging-starts:JUDGE-01",),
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
