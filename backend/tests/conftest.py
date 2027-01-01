import os
import secrets

from fastapi.testclient import TestClient

from app import auth, event_intelligence, event_setup, main

TEST_ORIGIN = "http://testserver"


def configure_test_auth(monkeypatch, database_path):
    test_password = secrets.token_urlsafe(24)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("FRONTEND_ORIGIN", TEST_ORIGIN)
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    monkeypatch.setenv("AUTH_SESSION_TTL_SECONDS", "3600")
    monkeypatch.setenv("CAMPUSCONNECT_ADMIN_PASSWORD_HASH", auth.hash_password(test_password))
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", test_password)
    monkeypatch.setattr(auth, "DATABASE_PATH", database_path)
    monkeypatch.setattr(event_intelligence, "DB_PATH", database_path)
    monkeypatch.setattr(event_setup, "DB_PATH", database_path)
    monkeypatch.setattr(main, "DATABASE_PATH", database_path)
    return test_password


def login_test_client(client: TestClient) -> str:
    response = client.post(
        "/api/auth/login",
        json={"password": os.environ["CAMPUSCONNECT_TEST_PASSWORD"]},
        headers={"Origin": TEST_ORIGIN},
    )
    assert response.status_code == 200
    csrf_token = response.json()["csrf_token"]
    client.headers.update({"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf_token})
    return csrf_token
