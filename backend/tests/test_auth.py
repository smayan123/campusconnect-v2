from datetime import datetime, timezone
import os
import secrets

import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app import auth, event_intelligence, main
from conftest import TEST_ORIGIN, configure_test_auth, login_test_client


@pytest.fixture
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "auth-test.db"
    configure_test_auth(monkeypatch, database_path)
    event_intelligence.init_db()
    main.initialize_database()
    with TestClient(main.app) as test_client:
        yield test_client


def _login(client: TestClient, password: str | None = None):
    return client.post(
        "/api/auth/login",
        json={"password": password or os.environ["CAMPUSCONNECT_TEST_PASSWORD"]},
        headers={"Origin": TEST_ORIGIN},
    )


def _csrf(client: TestClient, csrf_token: str):
    return {"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf_token}


def test_password_hash_uses_scrypt_and_verifies_without_plaintext_storage():
    password = secrets.token_urlsafe(24)
    encoded = auth.hash_password(password)
    assert encoded.startswith("scrypt$16384$8$1$")
    assert auth.verify_password(password, encoded)
    assert not auth.verify_password(secrets.token_urlsafe(24), encoded)
    assert password not in encoded


def test_login_sets_http_only_session_cookie_with_expiration(client):
    response = _login(client)
    assert response.status_code == 200
    assert response.json()["authenticated"] is True
    assert response.json()["csrf_token"]
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/" in cookie
    assert "max-age=3600" in cookie
    assert "secure" not in cookie


def test_incorrect_password_is_rejected(client):
    response = _login(client, secrets.token_urlsafe(24))
    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect password."


def test_missing_password_configuration_fails_closed(client, monkeypatch):
    monkeypatch.delenv("CAMPUSCONNECT_ADMIN_PASSWORD_HASH", raising=False)
    response = _login(client)
    assert response.status_code == 503


def test_malformed_password_hash_fails_closed(client, monkeypatch):
    monkeypatch.setenv("CAMPUSCONNECT_ADMIN_PASSWORD_HASH", "invalid-config")
    assert _login(client).status_code == 503


def test_login_rejects_untrusted_origin(client):
    response = client.post(
        "/api/auth/login",
        json={"password": os.environ["CAMPUSCONNECT_TEST_PASSWORD"]},
        headers={"Origin": "https://untrusted.example"},
    )
    assert response.status_code == 403


def test_session_restores_after_refresh_and_protected_event_reads_work(client):
    login = _login(client)
    csrf_token = login.json()["csrf_token"]

    restored = client.get("/api/auth/session")
    assert restored.status_code == 200
    assert restored.json()["csrf_token"] == csrf_token
    for path in (
        "/api/event/teams",
        "/api/event/incidents",
        "/api/event/dispatches",
        "/api/event/room-changes",
        "/api/event/summary",
    ):
        assert client.get(path).status_code == 200


def test_organizer_apis_reject_unauthenticated_requests(client):
    paths = (
        "/api/calls",
        "/api/voice/outcomes",
        "/api/voice/sessions",
        "/api/actions",
        "/api/actions/ACTION-NOT-FOUND",
        "/api/incidents",
        "/api/room-changes",
        "/api/participant-responses",
        "/api/event/teams",
        "/api/event/incidents",
        "/api/event/dispatches",
        "/api/event/room-changes",
        "/api/event/summary",
    )
    for path in paths:
        assert client.get(path).status_code == 401, path


def test_csrf_is_required_for_cookie_authenticated_mutations(client):
    login = _login(client)
    csrf_token = login.json()["csrf_token"]
    path = "/api/event/seed-demo"

    rejected = client.post(path, headers={"Origin": TEST_ORIGIN})
    assert rejected.status_code == 403

    accepted = client.post(path, headers=_csrf(client, csrf_token))
    assert accepted.status_code == 200

    bad_origin = client.post(
        path,
        headers={"Origin": "https://untrusted.example", "X-CSRF-Token": csrf_token},
    )
    assert bad_origin.status_code == 403


def test_session_expiration_invalidates_cookie_and_protected_route(client):
    login = _login(client)
    session_id = client.cookies.get(auth.SESSION_COOKIE_NAME)
    assert session_id
    with auth._connect() as connection:
        connection.execute(
            "UPDATE auth_sessions SET expires_at=? WHERE session_id_hash=?",
            (int(datetime.now(timezone.utc).timestamp()) - 1, auth._session_id_hash(session_id)),
        )

    assert client.get("/api/auth/session").status_code == 401
    assert client.get("/api/event/teams").status_code == 401


def test_logout_invalidates_only_the_current_session(client):
    first_login = _login(client)
    first_csrf = first_login.json()["csrf_token"]
    second = TestClient(main.app)
    second_login = _login(second)
    assert second_login.status_code == 200

    logout = client.post("/api/auth/logout", headers=_csrf(client, first_csrf))
    assert logout.status_code == 200
    assert client.get("/api/auth/session").status_code == 401
    assert second.get("/api/event/teams").status_code == 200
    second.close()


def test_production_session_cookie_is_secure(client, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("AUTH_COOKIE_SECURE", raising=False)
    response = _login(client)
    assert response.status_code == 200
    assert "secure" in response.headers["set-cookie"].lower()


def test_twilio_signed_webhook_does_not_need_browser_session(client, monkeypatch):
    auth_token = secrets.token_urlsafe(32)
    base_url = "https://campusconnect.example"
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", auth_token)
    monkeypatch.setenv("PUBLIC_BASE_URL", base_url)
    payload = {"SpeechResult": "I am running late", "CallSid": "CA_AUTH_WEBHOOK"}
    signature = RequestValidator(auth_token).compute_signature(
        f"{base_url}/api/voice/respond", payload
    )

    response = client.post(
        "/api/voice/respond",
        data=payload,
        headers={"X-Twilio-Signature": signature},
    )
    assert response.status_code == 200


def test_authenticated_mock_event_workflow_survives_logout_and_relogin(client, monkeypatch):
    monkeypatch.setattr(main, "MOCK_CALLS", True)
    csrf_token = login_test_client(client)
    csrf = _csrf(client, csrf_token)
    assert main.MOCK_CALLS is True

    assert client.post("/api/event/seed-demo", headers=csrf).status_code == 200
    teams = client.get("/api/event/teams")
    assert teams.status_code == 200
    assert len(teams.json()) == 3

    incident_response = client.post(
        "/api/event/incidents",
        json={
            "team_id": "TEAM-12",
            "participant_id": "P12-B",
            "kind": "missing_participant",
            "description": "Synthetic missed check-in",
            "priority": 1,
        },
        headers=csrf,
    )
    assert incident_response.status_code == 200
    incident_id = incident_response.json()["id"]
    dispatch_response = client.post(
        f"/api/event/incidents/{incident_id}/dispatch", headers=csrf
    )
    assert dispatch_response.status_code == 200
    dispatch_id = dispatch_response.json()["dispatch"]["id"]

    eta = client.post(
        f"/api/event/dispatches/{dispatch_id}/response",
        json={"message": "I will arrive in 12 minutes", "eta": "12 minutes"},
        headers=csrf,
    )
    assert eta.status_code == 200
    followup = client.post(
        f"/api/event/dispatches/{dispatch_id}/follow-up", headers=csrf
    )
    action_id = followup.json()["organizer_action"]["id"]

    approved = client.patch(
        f"/api/actions/{action_id}/status",
        json={"status": "Approved"},
        headers=csrf,
    )
    assert approved.status_code == 200
    executed = client.post(
        f"/api/actions/{action_id}/execute",
        json={"confirm_real_call": False},
        headers=csrf,
    )
    assert executed.status_code == 200
    assert executed.json()["execution"]["mode"] == "simulation"
    assert executed.json()["execution"]["real_world_action_performed"] is False

    arrived = client.post(
        f"/api/event/dispatches/{dispatch_id}/response",
        json={"message": "I have arrived", "arrived": True},
        headers=csrf,
    )
    assert arrived.status_code == 200
    assert arrived.json()["incident"]["status"] == "arrived"

    assert client.post("/api/auth/logout", headers=csrf).status_code == 200
    assert client.get("/api/event/teams").status_code == 401
    csrf = login_test_client(client)
    assert client.get("/api/event/teams").status_code == 200
    persisted_dispatches = client.get("/api/event/dispatches").json()
    assert next(item for item in persisted_dispatches if item["id"] == dispatch_id)["status"] == "arrived"
    persisted_actions = client.get("/api/actions").json()
    assert next(item for item in persisted_actions if item["id"] == action_id)["status"] == "Completed"
