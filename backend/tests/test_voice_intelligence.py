import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app import auth, event_intelligence, main
from app.ai.agent import parse_eta_minutes, process_participant_response


@pytest.fixture
def isolated_database(tmp_path, monkeypatch):
    database_path = tmp_path / "voice-test.db"
    monkeypatch.setattr(auth, "DATABASE_PATH", database_path)
    monkeypatch.setattr(event_intelligence, "DB_PATH", database_path)
    monkeypatch.setattr(main, "DATABASE_PATH", database_path)
    event_intelligence.init_db()
    main.initialize_database()
    return database_path
from app.ai.voice_handler import process_eta_response, process_voice_response


def test_voice_eta_compound_duration_and_round_half_up():
    assert parse_eta_minutes("1 hour 30 minutes") == 90
    assert parse_eta_minutes("2.5 minutes") == 3
    assert process_eta_response("1 hour 30 minutes")["analysis"]["eta_minutes"] == 90


def test_voice_eta_prompt_accepts_bare_number_but_not_clock_time():
    assert process_eta_response("15")["analysis"]["eta_minutes"] == 15
    assert process_eta_response("in 3pm")["analysis"]["eta_minutes"] is None
    assert process_eta_response("Room 204")["analysis"]["eta_minutes"] is None


def test_curly_apostrophe_is_normalized_for_absence_intent():
    result = process_participant_response("I can’t attend today")
    assert result["intent"] == "not_attending"
    assert result["available"] is False


def test_help_eta_and_team_notification_are_all_preserved():
    message = "I need help finding Room 301, I'll be there in 15 minutes, and tell my team"
    result = process_participant_response(message)

    assert result["intent"] == "help_request"
    assert result["needs_help"] is True
    assert result["room_number"] == "301"
    assert result["eta_minutes"] == 15
    assert result["notify_team"] is True

    voice = process_voice_response(message)
    assert "need help finding Room 301" in str(voice["twiml"])
    assert "arrive in 15 minutes" in str(voice["twiml"])


def test_past_arrival_is_not_classified_as_future_eta():
    result = process_participant_response("I arrived 10 minutes ago")
    assert result["intent"] == "arrived"
    assert result["eta_minutes"] is None


def test_non_arrival_later_and_almost_there_are_not_false_help_or_late():
    later = process_participant_response("I'll talk to you later")
    assert later["intent"] == "unknown"
    assert later["needs_help"] is False

    almost = process_participant_response("I'm almost there")
    assert almost["intent"] == "late_arrival"
    assert almost["needs_help"] is False


def test_text_response_generates_an_eta_action(isolated_database):
    result = process_participant_response("I'm on my way in 20 minutes")
    actions = main.generate_actions(result)

    eta_actions = [action for action in actions if action["type"] == "late_arrival_update"]
    assert len(eta_actions) == 1
    assert eta_actions[0]["eta_minutes"] == 20



def test_spoken_twenty_five_and_extremely_large_eta_are_safe():
    assert parse_eta_minutes("twenty five minutes") == 25
    assert parse_eta_minutes(f"{'9' * 80} minutes") is None


def test_no_problem_reassurance_is_not_misclassified_as_help():
    result = process_participant_response("No problem, I'll be there in 10 minutes")
    assert result["intent"] == "late_arrival"
    assert result["needs_help"] is False
    assert result["eta_minutes"] == 10



def test_negated_issue_reassurance_does_not_trigger_help():
    for message in (
        "Not an issue, I'll be there in 10 minutes",
        "No issues, I'm on my way in 12 minutes",
        "Without any problems, I'll arrive in 15 minutes",
    ):
        result = process_participant_response(message)
        assert result["needs_help"] is False
        assert result["intent"] == "late_arrival"


def test_common_spoken_eta_numbers_include_twelve_fifty_and_half_hour():
    assert parse_eta_minutes("twelve minutes") == 12
    assert parse_eta_minutes("fifty minutes") == 50
    assert parse_eta_minutes("half an hour") == 30
    assert parse_eta_minutes("half hour") == 30



def test_twilio_eta_callback_creates_one_persisted_action(
    isolated_database, monkeypatch
):
    call_sid = "CA_INTEGRATION_001"
    call = {
        "id": call_sid,
        "call_sid": call_sid,
        "name": "Asha",
        "team": "Team 12",
        "status": "Queued",
        "phoneNumber": "+919999999999",
    }
    main.save_call(call)

    token = "test-auth-token"
    base_url = "https://campusconnect.example"
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", token)
    monkeypatch.setenv("PUBLIC_BASE_URL", base_url)
    client = TestClient(main.app)
    validator = RequestValidator(token)

    # The first signed voice turn asks for an ETA; the second records it.
    respond_payload = {
        "SpeechResult": "I am running late",
        "CallSid": call_sid,
    }
    respond_url = f"{base_url}/api/voice/respond"
    respond_signature = validator.compute_signature(respond_url, respond_payload)
    response = client.post(
        "/api/voice/respond",
        data=respond_payload,
        headers={"X-Twilio-Signature": respond_signature},
    )
    assert response.status_code == 200
    session = main.get_voice_session(call_sid)
    assert session and session["stage"] == "awaiting_eta"

    def post_eta(message):
        payload = {"SpeechResult": message, "CallSid": call_sid}
        url = f"{base_url}/api/voice/eta"
        signature = validator.compute_signature(url, payload)
        return client.post(
            "/api/voice/eta",
            data=payload,
            headers={"X-Twilio-Signature": signature},
        )

    eta_response = post_eta("1.5 hours")
    assert eta_response.status_code == 200
    actions = [
        action for action in main.get_actions()
        if action.get("type") == "late_arrival_update"
    ]
    assert len(actions) == 1
    assert actions[0]["call_sid"] == call_sid
    assert actions[0]["eta_minutes"] == 90
    assert main.find_call_by_sid(call_sid)["eta_minutes"] == 90

    # A retried signed Twilio callback updates the same action instead of duplicating it.
    retry_response = post_eta("2 hours")
    assert retry_response.status_code == 200
    actions = [
        action for action in main.get_actions()
        if action.get("type") == "late_arrival_update"
    ]
    assert len(actions) == 1
    assert actions[0]["eta_minutes"] == 120
    assert main.find_call_by_sid(call_sid)["eta_minutes"] == 120


def test_locked_room_access_issue_is_classified_as_help():
    result = process_participant_response(
        "The lab room is locked and I can't get in. Please help."
    )

    assert result["intent"] == "help_request"
    assert result["needs_help"] is True
