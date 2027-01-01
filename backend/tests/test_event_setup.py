from app import event_setup


def test_foundation_seed_creates_expected_synthetic_dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(event_setup, "DB_PATH", tmp_path / "foundation.db")
    result = event_setup.seed_foundation()

    assert result["teams"] == 50
    assert result["participants"] == 200
    assert result["rooms"] == 70
    assert result["judges"] == 10
    assert result["organizer_contacts"] == 10

    from app import event_intelligence
    monkeypatch.setattr(event_intelligence, "DB_PATH", event_setup.DB_PATH)
    teams = event_intelligence.all_rows("event_teams")
    assert len(teams) == 50
    assert all(len(team["participants"]) == 4 for team in teams)
    assert all(p["status"] == "unchecked" for team in teams for p in team["participants"])
    assert len({team["room"] for team in teams}) == 50
    # event_intelligence.all_rows intentionally returns newest rows first.
    # Assert room allocation by stable team ID, not incidental row order.
    teams_by_id = {team["id"]: team for team in teams}
    assert teams_by_id["TEAM-01"]["room"] == "101"
    assert teams_by_id["TEAM-35"]["room"] == "135"
    assert teams_by_id["TEAM-36"]["room"] == "201"
    assert teams_by_id["TEAM-50"]["room"] == "215"


def test_foundation_seed_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(event_setup, "DB_PATH", tmp_path / "foundation.db")
    event_setup.seed_foundation()
    event_setup.seed_foundation()
    assert len(event_setup._read_all("event_teams", "id")) == 50
    assert len(event_setup._read_all("event_setup_rooms", "room_number")) == 70


def test_event_config_defaults_to_kolkata_and_relative_milestones(tmp_path, monkeypatch):
    monkeypatch.setattr(event_setup, "DB_PATH", tmp_path / "foundation.db")
    event_setup.init_db()
    config = event_setup.get_config()
    assert config["timezone"] == "Asia/Kolkata"
    assert config["event_start_date"] is None
    assert any(item["id"] == "judging-starts" and item["day"] == 2 for item in config["milestones"])



def test_judge_assignment_and_verified_no_show_create_one_incident(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from conftest import configure_test_auth, login_test_client

    database_path = tmp_path / "judge-operations.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        updated = client.put(
            "/api/event/setup/judges/JUDGE-01",
            json={"name": "Dr. Example", "assigned_room": "101"},
        )
        assert updated.status_code == 200
        assert updated.json()["assigned_room"] == "101"

        invalid_room = client.put(
            "/api/event/setup/judges/JUDGE-01",
            json={"name": "Dr. Example", "assigned_room": "999"},
        )
        assert invalid_room.status_code == 422

        payload = {"status": "absent", "verifier": "Volunteer 3"}
        first = client.post("/api/event/setup/judges/JUDGE-01/check-in", json=payload)
        assert first.status_code == 200
        incident = first.json()["incident"]
        assert incident["kind"] == "judge_no_show"
        assert incident["judge_id"] == "JUDGE-01"
        assert incident["judge_name"] == "Dr. Example"

        second = client.post("/api/event/setup/judges/JUDGE-01/check-in", json=payload)
        assert second.status_code == 200
        assert second.json()["incident"]["id"] == incident["id"]

        incidents = client.get("/api/event/incidents").json()
        linked = [item for item in incidents if item.get("judge_id") == "JUDGE-01"]
        assert len(linked) == 1



def test_hospitality_requests_require_organizer_decision_before_fulfillment(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from conftest import configure_test_auth, login_test_client

    database_path = tmp_path / "hospitality.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        created = client.post(
            "/api/event/setup/hospitality/requests",
            json={
                "requester_type": "participant",
                "requester_id": "T01-P02",
                "team_id": "TEAM-01",
                "category": "snack",
                "item": "Fruit snack",
                "quantity": 2,
                "note": "During judging",
            },
        )
        assert created.status_code == 200
        request_id = created.json()["id"]
        assert created.json()["requester_name"] == "Aadhya Menon"

        premature = client.post(
            f"/api/event/setup/hospitality/requests/{request_id}/fulfill",
            json={"fulfilled_by": "Volunteer 1"},
        )
        assert premature.status_code == 409

        approved = client.post(
            f"/api/event/setup/hospitality/requests/{request_id}/decision",
            json={"status": "approved", "organizer": "Organizer 1"},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"

        fulfilled = client.post(
            f"/api/event/setup/hospitality/requests/{request_id}/fulfill",
            json={"fulfilled_by": "Hospitality Volunteer"},
        )
        assert fulfilled.status_code == 200
        assert fulfilled.json()["status"] == "fulfilled"

        judge_request = client.post(
            "/api/event/setup/hospitality/requests",
            json={
                "requester_type": "judge",
                "requester_id": "JUDGE-01",
                "category": "juice",
                "item": "Orange juice",
                "quantity": 1,
            },
        )
        assert judge_request.status_code == 200
        rejected = client.post(
            f"/api/event/setup/hospitality/requests/{judge_request.json()['id']}/decision",
            json={"status": "rejected", "organizer": "Organizer 1", "note": "Unavailable"},
        )
        assert rejected.status_code == 200
        assert rejected.json()["status"] == "rejected"

        requests = client.get("/api/event/setup/hospitality/requests").json()
        assert len(requests) == 2
        assert {item["status"] for item in requests} == {"fulfilled", "rejected"}
