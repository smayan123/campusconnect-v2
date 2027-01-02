from fastapi.testclient import TestClient

from app import event_setup, main
from conftest import configure_test_auth, login_test_client


def test_team_leader_submission_does_not_mark_attendance_present(tmp_path, monkeypatch):
    database_path = tmp_path / "checkin.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        link = client.post("/api/event/check-in/TEAM-01/link")
        assert link.status_code == 200
        token = link.json()["token"]

        public = client.get(f"/api/public/team-check-in/{token}")
        assert public.status_code == 200
        assert public.json()["team_name"] == "ByteForce"

        submission = client.post(
            f"/api/public/team-check-in/{token}",
            json={
                "leader_name": "Aarav Iyer",
                "arrived": True,
                "reported_participant_ids": ["T01-P01", "T01-P02"],
                "note": "All members reached the venue",
            },
        )
        assert submission.status_code == 200
        assert "remains unverified" in submission.json()["message"]

        teams = client.get("/api/event/check-in/teams").json()
        team = next(item for item in teams if item["id"] == "TEAM-01")
        assert team["leader_check_in"]["arrived"] is True
        assert [p["status"] for p in team["participants"]] == ["unchecked"] * 4


def test_volunteer_verification_updates_one_participant_and_audit_history(tmp_path, monkeypatch):
    database_path = tmp_path / "checkin-verify.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        response = client.post(
            "/api/event/check-in/TEAM-01/verify",
            json={
                "participant_id": "T01-P01",
                "status": "present",
                "verifier": "Volunteer 1",
            },
        )
        assert response.status_code == 200
        assert response.json()["participant"]["status"] == "present"

        team = next(
            item for item in client.get("/api/event/check-in/teams").json()
            if item["id"] == "TEAM-01"
        )
        assert team["participants"][0]["status"] == "present"
        assert [p["status"] for p in team["participants"][1:]] == ["unchecked"] * 3
        assert team["attendance_status"] == "partial"


def test_verified_absence_creates_one_linked_missing_participant_incident(tmp_path, monkeypatch):
    database_path = tmp_path / "checkin-absence.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        payload = {
            "participant_id": "T01-P03",
            "status": "absent",
            "verifier": "Volunteer 2",
        }
        first = client.post("/api/event/check-in/TEAM-01/verify", json=payload)
        assert first.status_code == 200
        incident = first.json()["incident"]
        assert incident["kind"] == "missing_participant"
        assert incident["team_id"] == "TEAM-01"
        assert incident["participant_id"] == "T01-P03"
        assert incident["participant_name"] == "Aditya Pillai"
        assert incident["status"] == "open"

        second = client.post("/api/event/check-in/TEAM-01/verify", json=payload)
        assert second.status_code == 200
        assert second.json()["incident"]["id"] == incident["id"]

        incidents = client.get("/api/event/incidents").json()
        linked = [
            item for item in incidents
            if item.get("team_id") == "TEAM-01"
            and item.get("participant_id") == "T01-P03"
        ]
        assert len(linked) == 1
        teams = client.get("/api/event/check-in/teams").json()
        team = next(item for item in teams if item["id"] == "TEAM-01")
        participant = next(p for p in team["participants"] if p["id"] == "T01-P03")
        assert participant["missing_incident_id"] == incident["id"]



def test_manual_missing_incident_requires_an_explicit_participant(tmp_path, monkeypatch):
    database_path = tmp_path / "checkin-manual-incident.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        missing_selection = client.post(
            "/api/event/incidents",
            json={
                "team_id": "TEAM-01",
                "kind": "missing_participant",
                "description": "Participant not at check-in",
            },
        )
        assert missing_selection.status_code == 422

        selected = client.post(
            "/api/event/incidents",
            json={
                "team_id": "TEAM-01",
                "participant_id": "T01-P04",
                "kind": "missing_participant",
                "description": "Participant not at check-in",
            },
        )
        assert selected.status_code == 200
        assert selected.json()["participant_name"] == "Ananya Reddy"


def test_leader_checkin_link_is_invalidated_when_reissued(tmp_path, monkeypatch):
    database_path = tmp_path / "checkin-reissue.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        first = client.post("/api/event/check-in/TEAM-01/link").json()["token"]
        second = client.post("/api/event/check-in/TEAM-01/link").json()["token"]
        assert first != second
        assert client.get(f"/api/public/team-check-in/{first}").status_code == 404
        assert client.get(f"/api/public/team-check-in/{second}").status_code == 200


def test_verified_arrival_resolves_existing_missing_participant_incident(tmp_path, monkeypatch):
    database_path = tmp_path / "checkin-resolve-incident.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        absent = client.post(
            "/api/event/check-in/TEAM-01/verify",
            json={
                "participant_id": "T01-P03",
                "status": "absent",
                "verifier": "Volunteer 1",
            },
        )
        assert absent.status_code == 200
        incident_id = absent.json()["incident"]["id"]

        present = client.post(
            "/api/event/check-in/TEAM-01/verify",
            json={
                "participant_id": "T01-P03",
                "status": "present",
                "verifier": "Volunteer 2",
            },
        )
        assert present.status_code == 200
        assert present.json()["participant"]["status"] == "present"
        assert present.json()["incident"]["id"] == incident_id
        assert present.json()["incident"]["status"] == "resolved"

        incidents = client.get("/api/event/incidents").json()
        linked = [item for item in incidents if item["id"] == incident_id]
        assert len(linked) == 1
        assert linked[0]["status"] == "resolved"
        assert linked[0]["timeline"][-1]["event"] == "participant_verified_present"
