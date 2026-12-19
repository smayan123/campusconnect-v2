"""Isolated integration test for CampusConnect voice ETA dispatch.

Run from the backend folder:
    python test_voice_dispatch.py

Uses a temporary SQLite database and does not modify campusconnect.db.
"""
import tempfile
from pathlib import Path

from app import main


def run_test():
    # Keep this test isolated from the project's real database.
    temp_dir = tempfile.TemporaryDirectory()
    main.DATABASE_PATH = Path(temp_dir.name) / "voice_dispatch_test.db"
    main.initialize_database()

    call = {
        "id": "CA_TEST_123",
        "call_sid": "CA_TEST_123",
        "name": "Asha",
        "team": "Team 12",
        "status": "Queued",
        "phoneNumber": "+919999999999",
    }
    main.save_call(call)
    main.CALLS.append(call)

    # First turn: participant says they are late, without giving an ETA.
    main.voice_respond(SpeechResult="I am running late", CallSid="CA_TEST_123")
    session = main.get_voice_session("CA_TEST_123")
    assert session and session["stage"] == "awaiting_eta", session

    # Second turn: participant gives a decimal ETA in hours.
    main.voice_eta(SpeechResult="1.5 hours", CallSid="CA_TEST_123")
    session = main.get_voice_session("CA_TEST_123")
    assert session["eta_minutes"] == 90, session
    assert session["stage"] == "eta_recorded", session

    updated_call = main.find_call_by_sid("CA_TEST_123")
    assert updated_call["eta_minutes"] == 90, updated_call

    dispatch_actions = [
        action for action in main.ACTIONS
        if action.get("type") == "late_arrival_update"
        and action.get("call_sid") == "CA_TEST_123"
    ]
    assert len(dispatch_actions) == 1, dispatch_actions
    assert dispatch_actions[0]["eta_minutes"] == 90, dispatch_actions

    # Replayed webhook updates the existing dispatch action, not a duplicate.
    main.voice_eta(SpeechResult="2 hours", CallSid="CA_TEST_123")
    dispatch_actions = [
        action for action in main.ACTIONS
        if action.get("type") == "late_arrival_update"
        and action.get("call_sid") == "CA_TEST_123"
    ]
    assert len(dispatch_actions) == 1, dispatch_actions
    assert dispatch_actions[0]["eta_minutes"] == 120, dispatch_actions
    assert main.find_call_by_sid("CA_TEST_123")["eta_minutes"] == 120

    # Confirm calls and actions can be loaded again from SQLite.
    main.CALLS.clear()
    main.ACTIONS.clear()
    main.VOICE_OUTCOMES.clear()
    main.initialize_database()
    assert main.find_call_by_sid("CA_TEST_123")["eta_minutes"] == 120
    persisted_actions = [
        action for action in main.ACTIONS
        if action.get("type") == "late_arrival_update"
        and action.get("call_sid") == "CA_TEST_123"
    ]
    assert len(persisted_actions) == 1, persisted_actions

    temp_dir.cleanup()
    print(
        "PASS: CallSid session persistence; 1.5-hour ETA parsed as 90 minutes; "
        "Live Call updated; organizer dispatch created; duplicate webhook "
        "handled; SQLite persistence verified."
    )


if __name__ == "__main__":
    run_test()
