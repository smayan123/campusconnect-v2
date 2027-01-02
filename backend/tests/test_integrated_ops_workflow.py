from fastapi.testclient import TestClient

from app import event_setup, main
from conftest import configure_test_auth, login_test_client


def test_integrated_checkin_incident_and_room_move_workflow(tmp_path, monkeypatch):
    database_path = tmp_path / "integrated-ops.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)

        # Leader submission is informational; it must not mark any member present.
        link_response = client.post("/api/event/check-in/TEAM-01/link")
        assert link_response.status_code == 200
        token = link_response.json()["token"]
        submission = client.post(
            f"/api/public/team-check-in/{token}",
            json={
                "leader_name": "Aarav Iyer",
                "arrived": True,
                "reported_participant_ids": ["T01-P01", "T01-P02"],
                "note": "Team arrived together",
            },
        )
        assert submission.status_code == 200
        team = next(
            item for item in client.get("/api/event/check-in/teams").json()
            if item["id"] == "TEAM-01"
        )
        assert [person["status"] for person in team["participants"]] == ["unchecked"] * 4

        # Only volunteer verification can create a missing-participant incident.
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
        duplicate = client.post(
            "/api/event/incidents",
            json={
                "team_id": "TEAM-01",
                "participant_id": "T01-P03",
                "kind": "missing_participant",
                "description": "Follow-up report for the same absence",
            },
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["id"] == incident_id

        present = client.post(
            "/api/event/check-in/TEAM-01/verify",
            json={
                "participant_id": "T01-P03",
                "status": "present",
                "verifier": "Volunteer 2",
            },
        )
        assert present.status_code == 200
        assert present.json()["incident"]["status"] == "resolved"

        # A destination is reserved while the team is being notified.
        created = client.post(
            "/api/event/room-changes",
            json={
                "old_room": "101",
                "new_room": "216",
                "affected_team_ids": ["TEAM-01"],
                "reason": "Integrated workflow test",
            },
        )
        assert created.status_code == 200
        change = created.json()
        dispatch_id = change["dispatches"][0]["id"]
        rooms = {room["room_number"]: room for room in client.get("/api/event/setup/rooms").json()}
        assert rooms["216"]["status"] == "reserved"

        first = client.post(
            f"/api/event/room-changes/{change['id']}/notify/{dispatch_id}/attempt",
            json={"outcome": "no_answer", "force": True},
        )
        assert first.status_code == 200
        assert first.json()["dispatch"]["notification_attempts"][-1]["recipient_name"] == "Aarav Iyer"

        second = client.post(
            f"/api/event/room-changes/{change['id']}/notify/{dispatch_id}/attempt",
            json={"outcome": "no_answer", "force": True},
        )
        assert second.status_code == 200
        assert second.json()["dispatch"]["notification_attempts"][-1]["recipient_name"] == "Aarav Iyer"

        third = client.post(
            f"/api/event/room-changes/{change['id']}/notify/{dispatch_id}/attempt",
            json={"outcome": "acknowledged", "force": True},
        )
        assert third.status_code == 200
        assert third.json()["change"]["status"] == "completed"
        assert third.json()["dispatch"]["notification_attempts"][-1]["recipient_name"] == "Aadhya Menon"

        final_teams = client.get("/api/event/check-in/teams").json()
        team = next(item for item in final_teams if item["id"] == "TEAM-01")
        assert team["room"] == "216"
        final_rooms = {
            room["room_number"]: room
            for room in client.get("/api/event/setup/rooms").json()
        }
        assert final_rooms["101"]["status"] == "available"
        assert final_rooms["216"]["status"] == "assigned"
        assert final_rooms["216"]["team_id"] == "TEAM-01"
