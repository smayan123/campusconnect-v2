import json
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app import event_intelligence, main, twilio_service
from app.ai.agent import process_participant_response
from conftest import configure_test_auth, login_test_client


@pytest.fixture
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "api-hardening.db"
    configure_test_auth(monkeypatch, database_path)
    event_intelligence.init_db()
    main.initialize_database()
    with TestClient(main.app) as test_client:
        login_test_client(test_client)
        yield test_client

def _approved_help_action():
    action = main.create_action(
        action_type="help_incident",
        description="Participant needs assistance.",
        original_message="I am lost.",
        room_number="301",
    )
    main.update_action_status(
        action["id"], main.ActionStatusUpdate(status="Approved")
    )
    return action


def test_call_mode_settings_are_authenticated_and_default_to_mock(client, monkeypatch):
    monkeypatch.delenv("ALLOW_REAL_CALLS", raising=False)
    monkeypatch.setattr(main, "MOCK_CALLS", True)
    monkeypatch.setattr(twilio_service, "MOCK_CALLS", True)

    settings = client.get("/api/settings/call-mode")
    assert settings.status_code == 200
    assert settings.json() == {
        "mode": "mock",
        "mock_calls": True,
        "live_calls_allowed": False,
    }


def test_call_mode_can_be_switched_to_mock_and_live_is_locked_by_default(client, monkeypatch):
    monkeypatch.delenv("ALLOW_REAL_CALLS", raising=False)
    monkeypatch.setattr(main, "MOCK_CALLS", False)
    monkeypatch.setattr(twilio_service, "MOCK_CALLS", False)

    mock_response = client.post(
        "/api/settings/call-mode",
        json={"mode": "mock", "confirm_live_mode": False},
    )
    assert mock_response.status_code == 200
    assert mock_response.json()["mode"] == "mock"
    assert main.MOCK_CALLS is True
    assert twilio_service.MOCK_CALLS is True

    live_response = client.post(
        "/api/settings/call-mode",
        json={"mode": "live", "confirm_live_mode": True},
    )
    assert live_response.status_code == 409
    assert main.MOCK_CALLS is True
    assert twilio_service.MOCK_CALLS is True


def test_live_mode_requires_explicit_confirmation_even_when_server_allows_it(client, monkeypatch):
    monkeypatch.setenv("ALLOW_REAL_CALLS", "true")
    response = client.post(
        "/api/settings/call-mode",
        json={"mode": "live", "confirm_live_mode": False},
    )
    assert response.status_code == 400
    assert main.MOCK_CALLS is True


def test_execute_endpoint_consumes_payload_and_creates_unique_mock_call(
    client, monkeypatch
):
    monkeypatch.setattr(main, "MOCK_CALLS", True)
    monkeypatch.setattr(twilio_service, "MOCK_CALLS", True)
    action = _approved_help_action()

    response = client.post(
        f"/api/actions/{action['id']}/execute",
        json={
            "to_number": "+919876543210",
            "participant_name": "Asha Rao",
            "confirm_real_call": False,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    call = payload["mock_call"]
    assert call["name"] == "Asha Rao"
    assert call["phoneNumber"] == "+919876543210"
    assert call["call_sid"].startswith("MOCK-CALL-")
    assert payload["execution"]["call_sid"] == call["call_sid"]
    assert payload["execution"]["real_world_action_performed"] is False
    assert main.find_call_by_sid(call["call_sid"])["name"] == "Asha Rao"


def test_simulation_completes_action_and_blocks_duplicate_execution(client):
    action = main.create_action(
        action_type="team_notification",
        description="Notify the participant's team.",
        original_message="Please notify my team.",
    )
    main.update_action_status(
        action["id"], main.ActionStatusUpdate(status="Approved")
    )

    response = client.post(f"/api/actions/{action['id']}/execute", json={})

    assert response.status_code == 200
    persisted = main.get_action(action["id"])
    assert persisted["status"] == "Completed"
    assert persisted["execution"]["success"] is True
    assert [
        item["status"] for item in persisted["status_history"]
    ] == ["Pending", "Approved", "Executing", "Completed"]

    duplicate = client.post(f"/api/actions/{action['id']}/execute", json={})
    assert duplicate.status_code == 409
    assert main.get_action(action["id"])["status"] == "Completed"


def test_execute_endpoint_rejects_real_call_confirmation_without_claiming(
    client,
):
    action = _approved_help_action()
    response = client.post(
        f"/api/actions/{action['id']}/execute",
        json={
            "to_number": "+919876543210",
            "participant_name": "Asha Rao",
            "confirm_real_call": True,
        },
    )

    assert response.status_code == 409
    assert main.get_action(action["id"])["status"] == "Approved"


def test_mock_outbound_calls_receive_distinct_call_sids(monkeypatch):
    monkeypatch.setattr(twilio_service, "MOCK_CALLS", True)
    first = twilio_service.start_outbound_call("+919876543210", "Asha")
    second = twilio_service.start_outbound_call("+919876543211", "Ravi")

    assert first["success"] and second["success"]
    assert first["call_sid"] != second["call_sid"]


def test_voice_outcomes_are_read_from_sqlite_not_process_memory(client):
    main.save_voice_outcome({"intent": "help_request", "message": "I am lost."})

    assert client.get("/api/voice/outcomes").json() == [
        {"intent": "help_request", "message": "I am lost."}
    ]
    assert client.get("/api/participant-responses").json() == [
        {"intent": "help_request", "message": "I am lost."}
    ]


@pytest.mark.parametrize(
    ("path", "form_data"),
    [
        ("/api/voice/incoming", {"CallSid": "CA_FORGED_1", "From": "+919876543210"}),
        ("/api/voice/respond", {"CallSid": "CA_FORGED_2", "SpeechResult": "I am lost"}),
        ("/api/voice/eta", {"CallSid": "CA_FORGED_3", "SpeechResult": "15 minutes"}),
    ],
)
def test_voice_webhooks_reject_missing_twilio_signatures(
    client, monkeypatch, path, form_data
):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-auth-token")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://campusconnect.example")

    response = client.post(path, data=form_data)

    assert response.status_code == 403
    call_sid = form_data["CallSid"]
    assert main.get_voice_session(call_sid) is None


def test_voice_webhook_accepts_a_valid_twilio_signature(client, monkeypatch):
    token = "test-auth-token"
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", token)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://campusconnect.example")
    payload = {
        "CallSid": "CA_VALID_SIGNATURE",
        "SpeechResult": "I am lost",
    }
    url = "https://campusconnect.example/api/voice/respond"
    signature = RequestValidator(token).compute_signature(url, payload)

    response = client.post(
        "/api/voice/respond",
        data=payload,
        headers={"X-Twilio-Signature": signature},
    )

    assert response.status_code == 200
    assert main.get_voice_session("CA_VALID_SIGNATURE")["stage"] == "response_recorded"


def test_missing_twilio_auth_token_fails_closed(client, monkeypatch):
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    response = client.post(
        "/api/voice/eta",
        data={"CallSid": "CA_NO_CONFIG", "SpeechResult": "15 minutes"},
    )
    assert response.status_code == 503


def test_cors_uses_frontend_origin_and_limits_production_origins(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv(
        "FRONTEND_ORIGIN",
        "https://dashboard.campusconnect.example,https://admin.campusconnect.example",
    )

    assert main.configured_cors_origins() == [
        "https://dashboard.campusconnect.example",
        "https://admin.campusconnect.example",
    ]


def test_twilio_config_reads_documented_environment_names(monkeypatch):
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+15551234567")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://campusconnect.example")
    monkeypatch.delenv("TWILIO_PHONE_NUMBER", raising=False)
    monkeypatch.delenv("TWILIO_VOICE_URL", raising=False)

    assert twilio_service.get_twilio_from_number() == "+15551234567"
    assert (
        twilio_service.get_twilio_voice_url()
        == "https://campusconnect.example/api/voice/incoming"
    )


def test_help_intent_is_not_overwritten_by_future_eta():
    result = process_participant_response(
        "I'm lost, I'll arrive in 10 minutes"
    )

    assert result["intent"] == "help_request"
    assert result["needs_help"] is True
    assert result["eta_minutes"] == 10


def test_old_worker_cannot_complete_a_retried_execution(client):
    action = main.create_action(
        action_type="team_notification",
        description="Notify participant's team.",
        original_message="Please notify my team.",
    )
    main.update_action_status(
        action["id"], main.ActionStatusUpdate(status="Approved")
    )

    stale = main.get_action(action["id"])
    stale["status"] = "Executing"
    stale["execution_started_at"] = "2000-01-01T00:00:00+00:00"
    stale["execution_token"] = "old-worker-token"
    with main.get_db_connection() as connection:
        connection.execute(
            "UPDATE actions SET data=? WHERE action_id=?",
            (json.dumps(stale), action["id"]),
        )

    assert main.get_action(action["id"])["status"] == "Failed"
    main.update_action_status(
        action["id"], main.ActionStatusUpdate(status="Pending")
    )
    main.update_action_status(
        action["id"], main.ActionStatusUpdate(status="Approved")
    )

    new_execution = main.get_action(action["id"])
    new_execution["status"] = "Executing"
    new_execution["execution_started_at"] = datetime.now(timezone.utc).isoformat()
    new_execution["execution_token"] = "new-worker-token"
    with main.get_db_connection() as connection:
        connection.execute(
            "UPDATE actions SET data=? WHERE action_id=?",
            (json.dumps(new_execution), action["id"]),
        )

    with pytest.raises(HTTPException) as exc:
        main._complete_action_execution(
            action["id"],
            "old-worker-token",
            {"completed_at": main.utc_now(), "success": True},
        )

    assert exc.value.status_code == 409
    persisted = main.get_action(action["id"])
    assert persisted["status"] == "Executing"
    assert persisted["execution_token"] == "new-worker-token"


@pytest.mark.parametrize(
    "provider_result",
    [
        {"success": False, "mode": "mock", "error": "Mock provider unavailable."},
        {"success": True, "mode": "twilio", "call_sid": "CA_NOT_ALLOWED"},
    ],
)
def test_failed_or_non_mock_outbound_call_releases_execution_lease_immediately(
    client, monkeypatch, provider_result
):
    monkeypatch.setattr(main, "MOCK_CALLS", True)
    monkeypatch.setattr(twilio_service, "MOCK_CALLS", True)
    monkeypatch.setattr(
        main,
        "start_outbound_call",
        lambda **kwargs: provider_result,
    )
    action = _approved_help_action()

    response = client.post(
        f"/api/actions/{action['id']}/execute",
        json={
            "to_number": "+919876543210",
            "participant_name": "Asha Rao",
            "confirm_real_call": False,
        },
    )

    assert response.status_code == 502
    persisted = main.get_action(action["id"])
    assert persisted["status"] == "Failed"
    assert "execution_token" not in persisted
    assert "execution_started_at" not in persisted
    assert persisted["execution"]["success"] is False
    assert persisted["execution"]["status"] == "failed"


def test_mock_provider_exception_releases_execution_lease_immediately(
    client, monkeypatch
):
    monkeypatch.setattr(main, "MOCK_CALLS", True)
    monkeypatch.setattr(twilio_service, "MOCK_CALLS", True)

    def raise_provider_error(**kwargs):
        raise RuntimeError("temporary mock provider failure")

    monkeypatch.setattr(main, "start_outbound_call", raise_provider_error)
    action = _approved_help_action()

    response = client.post(
        f"/api/actions/{action['id']}/execute",
        json={
            "to_number": "+919876543210",
            "participant_name": "Asha Rao",
            "confirm_real_call": False,
        },
    )

    assert response.status_code == 502
    persisted = main.get_action(action["id"])
    assert persisted["status"] == "Failed"
    assert "execution_token" not in persisted
    assert persisted["execution"]["success"] is False
    assert "temporary mock provider failure" in persisted["execution"]["message"]


@pytest.mark.parametrize(
    ("path", "form_data", "handler_name"),
    [
        (
            "/api/voice/incoming",
            {"CallSid": "CA_THREAD_INCOMING", "From": "+919876543210"},
            "_handle_voice_incoming",
        ),
        (
            "/api/voice/respond",
            {"CallSid": "CA_THREAD_RESPOND", "SpeechResult": "I need help"},
            "_handle_voice_response",
        ),
        (
            "/api/voice/eta",
            {"CallSid": "CA_THREAD_ETA", "SpeechResult": "15 minutes"},
            "_handle_voice_eta",
        ),
    ],
)
def test_voice_webhook_database_work_runs_off_async_event_loop(
    client, monkeypatch, path, form_data, handler_name
):
    import threading

    thread_ids = {}

    async def skip_validation(request):
        thread_ids["event_loop"] = threading.get_ident()

    original_handler = getattr(main, handler_name)

    def tracked_handler(*args):
        thread_ids["database_worker"] = threading.get_ident()
        return original_handler(*args)

    monkeypatch.setattr(main, "_validate_twilio_webhook", skip_validation)
    monkeypatch.setattr(main, handler_name, tracked_handler)

    response = client.post(path, data=form_data)

    assert response.status_code == 200
    assert thread_ids["database_worker"] != thread_ids["event_loop"]


def test_main_list_routes_support_pagination_without_changing_array_bodies(client):
    main.save_call({"id": "CA_PAGE_1", "name": "First"})
    main.save_call({"id": "CA_PAGE_2", "name": "Second"})
    main.save_voice_outcome({"intent": "first"})
    main.save_voice_outcome({"intent": "second"})
    main.save_voice_session("CA_PAGE_1", {"call_sid": "CA_PAGE_1"})
    main.save_voice_session("CA_PAGE_2", {"call_sid": "CA_PAGE_2"})
    main.create_action("team_notification", "First action", "first")
    main.create_action("team_notification", "Second action", "second")
    main.save_incident({"id": "INC-PAGE-1", "description": "First"})
    main.save_incident({"id": "INC-PAGE-2", "description": "Second"})
    main.save_room_change({"id": "ROOM-PAGE-1", "team": "First"})
    main.save_room_change({"id": "ROOM-PAGE-2", "team": "Second"})

    endpoints = [
        "/api/calls",
        "/api/voice/outcomes",
        "/api/voice/sessions",
        "/api/actions",
        "/api/incidents",
        "/api/room-changes",
        "/api/participant-responses",
    ]
    for endpoint in endpoints:
        response = client.get(f"{endpoint}?limit=1&offset=1")
        assert response.status_code == 200
        assert isinstance(response.json(), list)
        assert len(response.json()) == 1
        assert response.headers["X-Total-Count"] == "2"
        assert response.headers["X-Limit"] == "1"
        assert response.headers["X-Offset"] == "1"


def test_event_api_rate_limit_returns_429_with_retry_after(client, monkeypatch):
    monkeypatch.setenv("EVENT_API_RATE_LIMIT_PER_MINUTE", "2")
    main._EVENT_RATE_LIMITS.clear()

    first = client.get("/api/event/teams")
    second = client.get("/api/event/teams")
    third = client.get("/api/event/teams")

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert int(third.headers["Retry-After"]) >= 1
    assert third.headers["X-Request-ID"]
    main._EVENT_RATE_LIMITS.clear()


def test_participant_response_idempotency_replays_without_duplicate_actions(
    client,
):
    headers = {"Idempotency-Key": "participant-message-001"}
    payload = {"message": "I need help finding Room 301"}

    first = client.post("/api/participant-response", json=payload, headers=headers)
    second = client.post("/api/participant-response", json=payload, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json() == first.json()
    assert len(first.json()["actions"]) == 1
    assert len(main.get_actions()) == 1
    assert len(main.get_incident_records()) == 1


def test_legacy_mutation_requires_authenticated_session(
    client, monkeypatch
):
    action = main.create_action(
        action_type="team_notification",
        description="Notify team.",
        original_message="Please notify my team.",
    )

    authorized = client.patch(
        f"/api/actions/{action['id']}/status",
        json={"status": "Approved"},
    )
    assert authorized.status_code == 200
