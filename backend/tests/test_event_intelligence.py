import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from app import auth, event_intelligence as event
from app import main
from conftest import TEST_ORIGIN, configure_test_auth, login_test_client


@pytest.fixture
def isolated_database(tmp_path, monkeypatch):
    database_path = tmp_path / "campusconnect-test.db"
    configure_test_auth(monkeypatch, database_path)
    event.init_db()
    main.initialize_database()
    return database_path


def _create_team12_incident():
    event.seed_demo()
    incident = event.create_incident(event.IncidentCreate(
        team_id="TEAM-12",
        participant_id="P12-B",
        description="Participant missing at check-in",
        priority=1,
    ))
    dispatch = event.dispatch_incident(incident["id"])["dispatch"]
    return incident, dispatch


def test_eta_hours_and_minutes():
    assert event.parse_eta_minutes("1 hour 30 minutes") == 90


def test_eta_decimal_hours_and_minutes_round_half_up():
    assert event.parse_eta_minutes("1.5 hours") == 90
    assert event.parse_eta_minutes("2.5 minutes") == 3


def test_eta_spoken_number():
    assert event.parse_eta_minutes("twenty minutes") == 20


def test_eta_rejects_seconds_but_not_words_containing_sec():
    assert event.parse_eta_minutes("30 seconds") is None
    assert event.parse_eta_minutes("10 min, at the sector gate") == 10


def test_eta_does_not_treat_room_number_or_time_of_day_as_minutes():
    assert event.parse_eta_minutes("Room 204") is None
    assert event.parse_eta_minutes("204") is None
    assert event.parse_eta_minutes("in 3pm") is None
    assert event.parse_eta_minutes("in 25") == 25


def test_empty_room_change_target_is_not_all_teams(isolated_database):
    event.seed_demo()
    change = event.create_room_change(event.RoomChangeCreate(
        old_room="A-204",
        new_room="C-301",
        affected_team_ids=[],
    ))
    assert change["total_teams"] == 0
    assert change["dispatches"] == []
    assert change["status"] == "completed"


def test_omitted_room_change_targets_all_teams_in_old_room(isolated_database):
    event.seed_demo()
    change = event.create_room_change(event.RoomChangeCreate(
        old_room="A-204",
        new_room="C-301",
    ))
    # The demo data assigns only Team 12 to A-204; unrelated rooms are not notified.
    assert [item["team_id"] for item in change["dispatches"]] == ["TEAM-12"]
    assert change["status"] == "in_progress"


def test_zero_recipient_room_change_completes(isolated_database):
    event.seed_demo()
    change = event.create_room_change(event.RoomChangeCreate(
        old_room="Z-999",
        new_room="C-301",
    ))
    assert change["status"] == "completed"
    assert change["total_teams"] == 0



def test_room_changes_reserve_and_assign_exclusive_inventory_rooms(isolated_database, monkeypatch):
    from app import event_setup

    event_setup.seed_foundation()
    change = event.create_room_change(event.RoomChangeCreate(
        old_room="101",
        new_room="216",
        affected_team_ids=["TEAM-01"],
    ))
    assert change["total_teams"] == 1
    assert change["status"] == "in_progress"

    rooms = {room["room_number"]: room for room in event_setup._read_all("event_setup_rooms", "room_number")}
    assert rooms["216"]["status"] == "reserved"
    assert rooms["216"]["pending_change_id"] == change["id"]

    with pytest.raises(HTTPException) as reserved:
        event.create_room_change(event.RoomChangeCreate(
            old_room="102",
            new_room="216",
            affected_team_ids=["TEAM-02"],
        ))
    assert reserved.value.status_code == 409

    notification = change["dispatches"][0]
    completed = event.acknowledge_room_change(
        change["id"], notification["id"], event.AcknowledgeRequest(),
    )
    assert completed["status"] == "completed"
    assert event.get_row("event_teams", "TEAM-01")["room"] == "216"

    rooms = {room["room_number"]: room for room in event_setup._read_all("event_setup_rooms", "room_number")}
    assert rooms["101"]["status"] == "available"
    assert rooms["101"]["team_id"] is None
    assert rooms["216"]["status"] == "assigned"
    assert rooms["216"]["team_id"] == "TEAM-01"

    with pytest.raises(HTTPException) as assigned:
        event.create_room_change(event.RoomChangeCreate(
            old_room="102",
            new_room="216",
            affected_team_ids=["TEAM-02"],
        ))
    assert assigned.value.status_code == 409


def test_room_change_rejects_multiple_teams_for_one_destination(isolated_database):
    from app import event_setup

    event_setup.seed_foundation()
    second_team = event.get_row("event_teams", "TEAM-02")
    second_team["room"] = "101"
    event.put("event_teams", "TEAM-02", second_team)

    with pytest.raises(HTTPException) as error:
        event.create_room_change(event.RoomChangeCreate(
            old_room="101",
            new_room="216",
            affected_team_ids=["TEAM-01", "TEAM-02"],
        ))
    assert error.value.status_code == 422



def test_room_notification_retries_lead_once_then_team_members_without_real_calls(isolated_database):
    from app import event_setup

    event_setup.seed_foundation()
    change = event.create_room_change(event.RoomChangeCreate(
        old_room="101",
        new_room="216",
        affected_team_ids=["TEAM-01"],
    ))
    dispatch_id = change["dispatches"][0]["id"]
    outcomes = []
    for _ in range(5):
        result = event.attempt_room_notification(
            change["id"],
            dispatch_id,
            event.RoomNotificationAttempt(outcome="no_answer", force=True),
        )
        outcomes.append(result["dispatch"]["notification_attempts"][-1]["recipient_name"])

    assert outcomes == [
        "Aarav Iyer",
        "Aarav Iyer",
        "Aadhya Menon",
        "Aditya Pillai",
        "Ananya Reddy",
    ]
    assert result["dispatch"]["status"] == "unreachable"
    assert event.get_row("event_teams", "TEAM-01")["room"] == "101"

    terminal = event.attempt_room_notification(
        change["id"],
        dispatch_id,
        event.RoomNotificationAttempt(outcome="acknowledged", force=True),
    )
    assert len(terminal["dispatch"]["notification_attempts"]) == 5
    assert terminal["dispatch"]["status"] == "unreachable"


def test_room_notification_acknowledgement_completes_reserved_room_move(isolated_database):
    from app import event_setup

    event_setup.seed_foundation()
    change = event.create_room_change(event.RoomChangeCreate(
        old_room="101",
        new_room="216",
        affected_team_ids=["TEAM-01"],
    ))
    dispatch_id = change["dispatches"][0]["id"]
    result = event.attempt_room_notification(
        change["id"],
        dispatch_id,
        event.RoomNotificationAttempt(outcome="acknowledged", force=True),
    )

    assert result["dispatch"]["status"] == "acknowledged"
    assert result["dispatch"]["notification_attempts"][0]["mode"] == "simulation"
    assert "No phone call or SMS was sent" in result["note"]
    assert result["change"]["status"] == "completed"
    assert event.get_row("event_teams", "TEAM-01")["room"] == "216"
    rooms = {room["room_number"]: room for room in event_setup._read_all("event_setup_rooms", "room_number")}
    assert rooms["216"]["team_id"] == "TEAM-01"
    assert rooms["101"]["status"] == "available"


def test_concurrent_dispatch_responses_do_not_lose_updates(isolated_database):
    _, dispatch = _create_team12_incident()

    def respond(index):
        return event.record_dispatch_response(
            dispatch["id"],
            event.DispatchResponse(
                message=f"Running late, response {index}",
                eta="5 minutes",
            ),
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(respond, range(24)))

    saved = event.get_row("event_dispatches", dispatch["id"])
    assert saved["attempts"] == 24
    assert len(saved["timeline"]) == 25


def test_repeated_dispatch_reuses_arrived_dispatch_without_reopening(isolated_database):
    incident, first = _create_team12_incident()
    retry = event.dispatch_incident(incident["id"])["dispatch"]

    assert retry["id"] == first["id"]
    assert len([
        item for item in event.all_rows("event_dispatches")
        if item["incident_id"] == incident["id"]
    ]) == 1

    event.record_dispatch_response(
        first["id"], event.DispatchResponse(message="Here", arrived=True)
    )
    result = event.record_dispatch_response(
        retry["id"], event.DispatchResponse(message="Not sure when", eta=None)
    )

    assert result["incident"]["status"] == "arrived"


def test_followup_is_idempotent_and_uses_its_own_actions_table(isolated_database):
    _, dispatch = _create_team12_incident()
    first = event.create_lead_followup(dispatch["id"])["organizer_action"]
    second = event.create_lead_followup(dispatch["id"])["organizer_action"]

    assert first["id"] == second["id"]
    saved = event.get_row("actions", first["id"])
    assert saved["status"] == "Pending"


def test_followup_can_be_approved_without_a_prior_actions_get(isolated_database):
    _, dispatch = _create_team12_incident()
    action = event.create_lead_followup(dispatch["id"])["organizer_action"]

    updated = main.update_action_status(
        action["id"], main.ActionStatusUpdate(status="Approved")
    )
    assert updated["action"]["status"] == "Approved"


def test_action_execution_is_claimed_once_under_concurrency(isolated_database):
    _, dispatch = _create_team12_incident()
    action = event.create_lead_followup(dispatch["id"])["organizer_action"]
    main.update_action_status(
        action["id"], main.ActionStatusUpdate(status="Approved")
    )

    def execute():
        try:
            main.execute_action(action["id"])
            return "success"
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: execute(), range(2)))

    assert outcomes.count("success") == 1
    assert outcomes.count(409) == 1
    persisted = event.get_row("actions", action["id"])
    assert persisted["status"] == "Completed"
    assert persisted["status_history"][-1]["status"] == "Completed"
    assert len(persisted["execution_history"]) == 1


def test_needs_help_participant_call_approval_execution_and_arrival_are_persisted(
    isolated_database, monkeypatch
):
    monkeypatch.setattr(main, "MOCK_CALLS", True)
    incident, dispatch = _create_team12_incident()
    response = event.record_dispatch_response(
        dispatch["id"],
        event.DispatchResponse(message="I need help", needs_help=True),
    )
    action_id = response["dispatch"]["participant_call_action_id"]
    action = event.get_row("actions", action_id)
    assert action["incident_id"] == incident["id"]
    assert action["participant_id"] == "P12-B"
    assert action["status"] == "Pending"

    main.update_action_status(action_id, main.ActionStatusUpdate(status="Approved"))
    approved_incident = event.get_row("event_incidents", incident["id"])
    assert approved_incident["timeline"][-1]["event"] == "approval_granted"
    assert approved_incident["timeline"][-1]["action_id"] == action_id

    result = main.execute_action(action_id)
    call = main.find_call_by_sid(result["mock_call"]["call_sid"])
    assert call["incident_id"] == incident["id"]
    assert call["participant_id"] == "P12-B"
    assert call["action_id"] == action_id
    assert call["mode"] == "mock"
    assert result["action"]["status"] == "Completed"
    with pytest.raises(HTTPException) as duplicate_execution:
        main.execute_action(action_id)
    assert duplicate_execution.value.status_code == 409
    assert len(main.get_calls()) == 1

    persisted_incident = event.get_row("event_incidents", incident["id"])
    assert persisted_incident["status"] == "contact_pending"
    assert any(
        entry["event"] == "action_execution_completed"
        and entry.get("call_sid") == call["call_sid"]
        for entry in persisted_incident["timeline"]
    )

    eta_result = event.record_dispatch_response(
        dispatch["id"], event.DispatchResponse(message="20 minutes", eta="20 minutes")
    )
    assert eta_result["incident"]["status"] == "eta_received"
    assert main.find_call_by_sid(call["call_sid"])["eta_minutes"] == 20
    arrived = event.record_dispatch_response(
        dispatch["id"], event.DispatchResponse(message="Here", arrived=True)
    )
    assert arrived["incident"]["status"] == "arrived"
    assert main.find_call_by_sid(call["call_sid"])["status"] == "Connected"
    assert arrived["incident"]["timeline"][-1]["status"] == "arrived"


def test_team_lead_followup_transitions_are_audited_without_resolving_incident(
    isolated_database,
):
    incident, dispatch = _create_team12_incident()
    event.record_dispatch_response(
        dispatch["id"], event.DispatchResponse(message="I need help", needs_help=True)
    )
    action = event.create_lead_followup(dispatch["id"])["organizer_action"]
    main.update_action_status(action["id"], main.ActionStatusUpdate(status="Approved"))
    completed = main.execute_action(action["id"])["action"]
    saved_incident = event.get_row("event_incidents", incident["id"])
    event_names = [entry["event"] for entry in saved_incident["timeline"]]
    assert completed["status"] == "Completed"
    assert "approval_granted" in event_names
    assert "action_execution_started" in event_names
    assert "action_execution_completed" in event_names
    assert saved_incident["status"] == "followup_completed"


def test_rejected_participant_call_is_persisted_and_cannot_execute(isolated_database):
    incident, dispatch = _create_team12_incident()
    response = event.record_dispatch_response(
        dispatch["id"], event.DispatchResponse(message="Help", needs_help=True)
    )
    action_id = response["dispatch"]["participant_call_action_id"]
    calls_before = len(main.get_calls())
    main.update_action_status(action_id, main.ActionStatusUpdate(status="Rejected"))
    with pytest.raises(HTTPException) as exc:
        main.execute_action(action_id)
    assert exc.value.status_code == 409
    saved = event.get_row("event_incidents", incident["id"])
    assert any(
        entry["event"] == "approval_rejected" and entry["action_id"] == action_id
        for entry in saved["timeline"]
    )
    assert len(main.get_calls()) == calls_before


def test_duplicate_needs_help_response_reuses_participant_call_action(isolated_database):
    incident, dispatch = _create_team12_incident()
    first = event.record_dispatch_response(
        dispatch["id"], event.DispatchResponse(message="Help", needs_help=True)
    )
    second = event.record_dispatch_response(
        dispatch["id"], event.DispatchResponse(message="Still need help", needs_help=True)
    )
    actions = [
        action for action in event.all_rows("actions")
        if action.get("incident_id") == incident["id"]
        and action.get("type") == "participant_call"
    ]
    assert first["dispatch"]["participant_call_action_id"] == second["dispatch"]["participant_call_action_id"]
    assert len(actions) == 1



def test_empty_initial_voice_response_is_persisted_for_organizer_review(isolated_database, monkeypatch):
    async def skip_webhook_validation(_request):
        return None

    monkeypatch.setattr(main, "_validate_twilio_webhook", skip_webhook_validation)
    call_sid = "CA_EMPTY_INITIAL_RESPONSE"
    main.save_voice_session(call_sid, {
        "call_sid": call_sid,
        "participant_name": "Asha",
        "team": "Team 12",
        "stage": "awaiting_initial_response",
        "eta_minutes": None,
    })

    response = asyncio.run(
        main.voice_respond(None, SpeechResult="   ", CallSid=call_sid)
    )

    assert response.status_code == 200
    assert "could not understand" in response.body.decode().lower()

    outcome = main.get_voice_outcomes()[-1]
    assert outcome["stage"] == "initial_response"
    assert outcome["intent"] == "unknown"
    assert outcome["needs_review"] is True
    assert outcome["status"] == "needs_review"
    assert outcome["session_stage"] == "response_needs_review"
    assert outcome["participant_name"] == "Asha"
    assert outcome["team"] == "Team 12"

    saved_session = main.get_voice_session(call_sid)
    assert saved_session["stage"] == "response_needs_review"
    assert saved_session["last_intent"] == "unknown"
    assert saved_session["last_message"] == ""

    review_actions = [
        action for action in main.get_actions()
        if action.get("type") == "organizer_review"
    ]
    assert len(review_actions) == 1
    assert outcome["actions"][0]["id"] == review_actions[0]["id"]
    assert len(main.get_incident_records()) == 1


def test_get_action_reads_database_without_process_local_cache(isolated_database):
    _, dispatch = _create_team12_incident()
    action = event.create_lead_followup(dispatch["id"])["organizer_action"]

    assert main.get_action(action["id"])["id"] == action["id"]


def test_new_dispatch_does_not_reopen_an_arrived_incident(isolated_database):
    incident, first = _create_team12_incident()
    event.record_dispatch_response(
        first["id"], event.DispatchResponse(message="I am here", arrived=True)
    )

    event.dispatch_incident(incident["id"])
    saved_incident = event.get_row("event_incidents", incident["id"])
    assert saved_incident["status"] == "arrived"


def test_event_eta_rejects_weeks_and_parses_twenty_five():
    assert event.parse_eta_minutes("I will be back in 2 weeks") is None
    assert event.parse_eta_minutes("twenty five minutes") == 25


def test_event_eta_rejects_extremely_large_values_without_crashing():
    assert event.parse_eta_minutes(f"{'9' * 80} minutes") is None


def test_arrived_dispatch_is_terminal_for_later_vague_responses(isolated_database):
    _, dispatch = _create_team12_incident()
    event.record_dispatch_response(
        dispatch["id"],
        event.DispatchResponse(message="I have arrived", arrived=True),
    )
    result = event.record_dispatch_response(
        dispatch["id"],
        event.DispatchResponse(message="Thanks, see you there"),
    )
    assert result["dispatch"]["status"] == "arrived"
    assert result["organizer_action_required"] is False


def test_room_ack_ignores_claimed_identity(isolated_database):
    event.seed_demo()
    change = event.create_room_change(event.RoomChangeCreate(old_room="A-204", new_room="B-101"))
    notification = change["dispatches"][0]

    acknowledged = event.acknowledge_room_change(
        change["id"], notification["id"],
        event.AcknowledgeRequest(acknowledged_by="attacker"),
    )
    assert acknowledged["dispatches"][0]["acknowledged_by"] == "organizer"


def test_replayed_old_ack_cannot_revert_a_newer_room_assignment(isolated_database):
    event.seed_demo()

    old_change = event.create_room_change(event.RoomChangeCreate(old_room="A-204", new_room="B-101"))
    for item in old_change["dispatches"]:
        event.acknowledge_room_change(
            old_change["id"], item["id"], event.AcknowledgeRequest(),
        )
    assert event.get_row("event_teams", "TEAM-12")["room"] == "B-101"

    new_change = event.create_room_change(event.RoomChangeCreate(old_room="B-101", new_room="C-300"))
    for item in new_change["dispatches"]:
        event.acknowledge_room_change(
            new_change["id"], item["id"], event.AcknowledgeRequest(),
        )
    assert event.get_row("event_teams", "TEAM-12")["room"] == "C-300"

    event.acknowledge_room_change(
        old_change["id"], old_change["dispatches"][0]["id"],
        event.AcknowledgeRequest(acknowledged_by="forged identity"),
    )
    assert event.get_row("event_teams", "TEAM-12")["room"] == "C-300"


def test_startup_recovers_actions_left_executing(isolated_database):
    _, dispatch = _create_team12_incident()
    action = event.create_lead_followup(dispatch["id"])["organizer_action"]
    main.update_action_status(action["id"], main.ActionStatusUpdate(status="Approved"))
    interrupted = main.get_action(action["id"])
    interrupted["status"] = "Executing"
    interrupted["execution_started_at"] = "2026-12-20T10:00:00+00:00"
    with main.get_db_connection() as connection:
        connection.execute(
            "UPDATE actions SET data=? WHERE action_id=?",
            (__import__("json").dumps(interrupted), action["id"]),
        )

    main.initialize_database()
    recovered = main.get_action(action["id"])
    assert recovered["status"] == "Failed"
    assert recovered["execution"]["success"] is False
    assert "server restart" in recovered["execution"]["message"]



def test_startup_does_not_recover_a_recent_execution_from_another_worker(isolated_database):
    _, dispatch = _create_team12_incident()
    action = event.create_lead_followup(dispatch["id"])["organizer_action"]
    main.update_action_status(action["id"], main.ActionStatusUpdate(status="Approved"))
    running = main.get_action(action["id"])
    running["status"] = "Executing"
    running["execution_started_at"] = datetime.now(timezone.utc).isoformat()
    with main.get_db_connection() as connection:
        connection.execute(
            "UPDATE actions SET data=? WHERE action_id=?",
            (__import__("json").dumps(running), action["id"]),
        )

    # A second worker importing the application must not fail this live action.
    main.initialize_database()
    still_running = main.get_action(action["id"])
    assert still_running["status"] == "Executing"
    assert still_running["execution_started_at"] == running["execution_started_at"]
    assert still_running.get("execution") is None


def test_action_read_recovers_an_expired_execution_lease(isolated_database):
    _, dispatch = _create_team12_incident()
    action = event.create_lead_followup(dispatch["id"])["organizer_action"]
    main.update_action_status(action["id"], main.ActionStatusUpdate(status="Approved"))
    interrupted = main.get_action(action["id"])
    interrupted["status"] = "Executing"
    interrupted["execution_started_at"] = "2000-01-01T00:00:00+00:00"
    with main.get_db_connection() as connection:
        connection.execute(
            "UPDATE actions SET data=? WHERE action_id=?",
            (__import__("json").dumps(interrupted), action["id"]),
        )

    recovered = main.get_action(action["id"])
    assert recovered["status"] == "Failed"
    assert recovered["execution"]["success"] is False
    assert "expired worker lease" in recovered["execution"]["message"]


def test_twilio_eta_action_is_idempotent_across_workers(isolated_database, monkeypatch):
    class Unlocked:
        # Simulate separate application workers: their process-local locks
        # do not coordinate, so only SQLite can protect the shared record.
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

    monkeypatch.setattr(main, "ACTIONS_LOCK", Unlocked())

    def record_eta(minutes):
        return main.create_late_arrival_dispatch({
            "call_sid": "CA_CONCURRENT_ETA",
            "participant_name": "Asha",
            "team": "Team 12",
            "eta_minutes": minutes,
            "original_message": f"I will arrive in {minutes} minutes",
        })

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(record_eta, range(10, 34)))

    assert len({action["id"] for action in results}) == 1
    persisted = [
        action for action in event.all_rows("actions")
        if action.get("type") == "late_arrival_update"
        and action.get("call_sid") == "CA_CONCURRENT_ETA"
    ]
    assert len(persisted) == 1
    assert persisted[0]["eta_minutes"] in range(10, 34)


def test_concurrent_dispatch_retries_create_only_one_dispatch(isolated_database):
    event.seed_demo()
    incident = event.create_incident(event.IncidentCreate(
        team_id="TEAM-12",
        participant_id="P12-B",
        description="Participant missing at check-in",
        priority=1,
    ))

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda _: event.dispatch_incident(incident["id"])["dispatch"]["id"],
            range(16),
        ))

    assert len(set(results)) == 1
    stored = [
        item for item in event.all_rows("event_dispatches")
        if item["incident_id"] == incident["id"]
    ]
    assert len(stored) == 1


def test_unresolved_help_is_not_masked_by_legacy_arrived_dispatch(isolated_database):
    incident, dispatch = _create_team12_incident()
    event.record_dispatch_response(
        dispatch["id"],
        event.DispatchResponse(message="I need help", needs_help=True),
    )

    # Simulate a duplicate record created by an older version of the endpoint.
    legacy_duplicate = {
        **dispatch,
        "id": "DSP-LEGACY-ARRIVED",
        "status": "queued",
        "attempts": 0,
        "timeline": [{"event": "dispatch_queued", "at": event.now()}],
    }
    event.put("event_dispatches", legacy_duplicate["id"], legacy_duplicate)

    result = event.record_dispatch_response(
        legacy_duplicate["id"],
        event.DispatchResponse(message="I have arrived", arrived=True),
    )

    assert result["dispatch"]["status"] == "arrived"
    assert result["incident"]["status"] == "needs_help"


def test_importing_event_module_does_not_create_database_file(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    database_path = tmp_path / "import-only.db"
    env = os.environ.copy()
    env["CAMPUSCONNECT_DB_PATH"] = str(database_path)
    backend_directory = Path(__file__).resolve().parents[1]
    script = (
        "import os; from pathlib import Path; import app.event_intelligence; "
        "assert not Path(os.environ['CAMPUSCONNECT_DB_PATH']).exists()"
    )

    subprocess.run(
        [sys.executable, "-c", script],
        cwd=backend_directory,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def test_application_startup_initializes_both_database_schemas(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    database_path = tmp_path / "startup.db"
    monkeypatch.setattr(auth, "DATABASE_PATH", database_path)
    monkeypatch.setattr(event, "DB_PATH", database_path)
    monkeypatch.setattr(main, "DATABASE_PATH", database_path)

    with TestClient(main.app):
        assert database_path.exists()

    # Both schemas are available after startup without module-import side effects.
    assert event.get_row("event_teams", "not-seeded") is None
    with main.get_db_connection() as connection:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {"event_teams", "event_incidents", "event_dispatches", "calls", "actions"} <= tables



def test_stale_queued_dispatch_expires_and_retry_creates_fresh_dispatch(
    isolated_database, monkeypatch
):
    monkeypatch.setenv("EVENT_DISPATCH_QUEUE_TTL_SECONDS", "60")
    incident, dispatch = _create_team12_incident()

    stale = {**dispatch, "created_at": "2000-01-01T00:00:00+00:00"}
    event.put("event_dispatches", stale["id"], stale)

    result = event.dispatch_incident(incident["id"])
    expired = event.get_row("event_dispatches", dispatch["id"])

    assert result["dispatch_reused"] is False
    assert result["dispatch"]["id"] != dispatch["id"]
    assert expired["status"] == "expired"
    assert expired["timeline"][-1]["event"] == "dispatch_expired"
    assert event.get_row("event_incidents", incident["id"])["status"] == "contact_pending"


def test_stale_eta_dispatch_expires_after_eta_and_grace_period(
    isolated_database, monkeypatch
):
    monkeypatch.setenv("EVENT_DISPATCH_ETA_GRACE_SECONDS", "30")
    incident, dispatch = _create_team12_incident()
    event.record_dispatch_response(
        dispatch["id"],
        event.DispatchResponse(message="I will arrive in 1 minute", eta="1 minute"),
    )

    stale = event.get_row("event_dispatches", dispatch["id"])
    assert stale["status"] == "eta_received"
    # Simulate a pre-eta_received_at record with later unrelated activity.
    stale.pop("eta_received_at", None)
    stale["updated_at"] = event.now()
    for entry in reversed(stale["timeline"]):
        if entry.get("event") == "participant_response" and entry.get("eta_minutes"):
            entry["at"] = "2000-01-01T00:00:00+00:00"
            break
    event.put("event_dispatches", dispatch["id"], stale)

    result = event.dispatch_incident(incident["id"])
    expired = event.get_row("event_dispatches", dispatch["id"])

    assert result["dispatch_reused"] is False
    assert result["dispatch"]["id"] != dispatch["id"]
    assert expired["status"] == "expired"
    assert expired["timeline"][-1]["previous_status"] == "eta_received"


def test_needs_help_dispatch_does_not_expire_automatically(isolated_database):
    incident, dispatch = _create_team12_incident()
    event.record_dispatch_response(
        dispatch["id"],
        event.DispatchResponse(message="I need help", needs_help=True),
    )
    stale = event.get_row("event_dispatches", dispatch["id"])
    stale["updated_at"] = "2000-01-01T00:00:00+00:00"
    event.put("event_dispatches", dispatch["id"], stale)

    result = event.dispatch_incident(incident["id"])

    assert result["dispatch_reused"] is True
    assert result["dispatch"]["id"] == dispatch["id"]
    assert event.get_row("event_dispatches", dispatch["id"])["status"] == "needs_help"


def test_event_intelligence_http_routes_require_authenticated_session(
    isolated_database, monkeypatch
):
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        assert client.get("/api/event/teams").status_code == 401
        login_test_client(client)
        response = client.get(
            "/api/event/teams",
        )
        assert response.status_code == 200
        assert response.json() == []

        summary = client.get(
            "/api/event/summary",
        )
        assert summary.status_code == 200


def test_event_intelligence_http_routes_fail_closed_without_password_hash(
    isolated_database, monkeypatch
):
    from fastapi.testclient import TestClient

    monkeypatch.delenv("CAMPUSCONNECT_ADMIN_PASSWORD_HASH", raising=False)
    with TestClient(main.app) as client:
        response = client.post(
            "/api/auth/login",
            json={"password": os.environ["CAMPUSCONNECT_TEST_PASSWORD"]},
            headers={"Origin": TEST_ORIGIN},
        )
    assert response.status_code == 503


def test_followup_activity_does_not_extend_eta_dispatch_expiry(
    isolated_database, monkeypatch
):
    monkeypatch.setenv("EVENT_DISPATCH_ETA_GRACE_SECONDS", "30")
    incident, dispatch = _create_team12_incident()
    event.record_dispatch_response(
        dispatch["id"],
        event.DispatchResponse(message="I will arrive in 1 minute", eta="1 minute"),
    )
    saved = event.get_row("event_dispatches", dispatch["id"])
    assert saved["eta_received_at"] == saved["updated_at"]
    saved["eta_received_at"] = "2000-01-01T00:00:00+00:00"
    event.put("event_dispatches", dispatch["id"], saved)

    event.create_lead_followup(dispatch["id"])
    after_followup = event.get_row("event_dispatches", dispatch["id"])
    assert after_followup["updated_at"] != after_followup["eta_received_at"]

    result = event.dispatch_incident(incident["id"])
    expired = event.get_row("event_dispatches", dispatch["id"])
    assert result["dispatch_reused"] is False
    assert expired["status"] == "expired"


def test_event_intelligence_lists_are_paginated_and_keep_array_responses(
    isolated_database, monkeypatch
):
    from fastapi.testclient import TestClient

    event.seed_demo()
    for index in range(2):
        incident = event.create_incident(event.IncidentCreate(
            team_id="TEAM-12",
            participant_id="P12-B",
            kind="pagination_test",
            description=f"Pagination fixture {index}",
            priority=1,
        ))
        event.dispatch_incident(incident["id"])
        event.create_room_change(event.RoomChangeCreate(
            old_room="A-204",
            new_room=f"C-{301 + index}",
            affected_team_ids=[],
        ))

    with TestClient(main.app) as client:
        login_test_client(client)
        for endpoint in (
            "/api/event/teams",
            "/api/event/incidents",
            "/api/event/dispatches",
            "/api/event/room-changes",
        ):
            response = client.get(f"{endpoint}?limit=1&offset=1")
            assert response.status_code == 200
            assert isinstance(response.json(), list)
            assert len(response.json()) == 1
            assert response.headers["X-Total-Count"] in {"2", "3"}
            assert response.headers["X-Limit"] == "1"
            assert response.headers["X-Offset"] == "1"


def test_manual_missing_incident_creation_reuses_active_incident(isolated_database):
    event.seed_demo()
    payload = event.IncidentCreate(
        team_id="TEAM-12",
        participant_id="P12-B",
        kind="missing_participant",
        description="Participant not at check-in",
    )
    first = event.create_incident(payload)
    second = event.create_incident(payload)

    assert first["id"] == second["id"]
    assert second["duplicate_reused"] is True
    linked = [
        item for item in event.all_rows("event_incidents")
        if item.get("team_id") == "TEAM-12"
        and item.get("participant_id") == "P12-B"
        and item.get("status") not in {"arrived", "resolved", "closed"}
    ]
    assert len(linked) == 1


def test_room_change_can_be_cancelled_and_releases_its_reservation(isolated_database):
    from app import event_setup

    event_setup.seed_foundation()
    change = event.create_room_change(event.RoomChangeCreate(
        old_room="101",
        new_room="216",
        affected_team_ids=["TEAM-01"],
    ))
    assert change["status"] == "in_progress"

    cancelled = event.cancel_room_change(change["id"])
    assert cancelled["status"] == "cancelled"
    assert cancelled["dispatches"][0]["status"] == "cancelled"

    rooms = {
        room["room_number"]: room
        for room in event_setup._read_all("event_setup_rooms", "room_number")
    }
    assert rooms["216"]["status"] == "available"
    assert rooms["216"].get("pending_change_id") is None
    assert event.get_row("event_teams", "TEAM-01")["room"] == "101"

    again = event.cancel_room_change(change["id"])
    assert again["status"] == "cancelled"
