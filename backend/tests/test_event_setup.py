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



def test_seed_repair_preserves_attendance_judge_and_room_progress(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(event_setup, "DB_PATH", tmp_path / "preserve-seed.db")
    event_setup.seed_foundation()

    with event_setup.connect() as db:
        team_row = db.execute(
            "SELECT data FROM event_teams WHERE id='TEAM-01'"
        ).fetchone()
        team = json.loads(team_row["data"])
        team["participants"][0]["status"] = "present"
        team["participants"][0]["checked_in_at"] = "2027-01-01T10:00:00+00:00"
        db.execute(
            "UPDATE event_teams SET data=? WHERE id='TEAM-01'",
            (json.dumps(team),),
        )
        judge_row = db.execute(
            "SELECT data FROM event_setup_judges WHERE judge_id='J01'"
        ).fetchone()
        judge = json.loads(judge_row["data"])
        judge["name"] = "Dr. Preserved"
        judge["assigned_room"] = "101"
        judge["check_in_status"] = "present"
        event_setup._save(db, "event_setup_judges", "judge_id", "J01", judge)
        room_row = db.execute(
            "SELECT data FROM event_setup_rooms WHERE room_number='216'"
        ).fetchone()
        room = json.loads(room_row["data"])
        room["status"] = "reserved"
        room["pending_change_id"] = "ROOM-TEST"
        event_setup._save(db, "event_setup_rooms", "room_number", "216", room)

    event_setup.seed_foundation()

    teams = {team["id"]: team for team in event_setup._read_all("event_teams", "id")}
    assert teams["TEAM-01"]["participants"][0]["status"] == "present"
    judges = {judge["id"]: judge for judge in event_setup._read_all("event_setup_judges", "judge_id")}
    assert judges["J01"]["name"] == "Dr. Preserved"
    assert judges["J01"]["assigned_room"] == "101"
    assert judges["J01"]["check_in_status"] == "present"
    rooms = {room["room_number"]: room for room in event_setup._read_all("event_setup_rooms", "room_number")}
    assert rooms["216"]["status"] == "reserved"
    assert rooms["216"]["pending_change_id"] == "ROOM-TEST"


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
            "/api/event/setup/judges/J01",
            json={"name": "Dr. Example"},
        )
        assert updated.status_code == 200
        assert updated.json()["assigned_room"] is None

        payload = {"status": "absent", "verifier": "Volunteer 3"}
        first = client.post("/api/event/setup/judges/J01/check-in", json=payload)
        assert first.status_code == 200
        incident = first.json()["incident"]
        assert incident["kind"] == "judge_no_show"
        assert incident["judge_id"] == "J01"
        assert incident["judge_name"] == "Dr. Example"

        second = client.post("/api/event/setup/judges/J01/check-in", json=payload)
        assert second.status_code == 200
        assert second.json()["incident"]["id"] == incident["id"]

        incidents = client.get("/api/event/incidents").json()
        linked = [item for item in incidents if item.get("judge_id") == "J01"]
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
                "requester_id": "J01",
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


def test_judges_receive_unique_spare_rooms_only_on_verified_present_checkin(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    from conftest import configure_test_auth, login_test_client

    database_path = tmp_path / "judge-room-checkin.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        judges = client.get("/api/event/setup/judges").json()
        assert [judge["id"] for judge in judges] == [f"J{i:02d}" for i in range(1, 11)]
        assert judges[0]["name"] == "Khozema Shipchandler"
        assert judges[0]["company"] == "Twilio"
        assert all(judge["assigned_room"] is None for judge in judges)

        absent = client.post(
            "/api/event/setup/judges/J01/check-in",
            json={"status": "absent", "verifier": "Volunteer 1"},
        )
        assert absent.status_code == 200
        assert absent.json()["judge"]["assigned_room"] is None

        for index in range(1, 11):
            response = client.post(
                f"/api/event/setup/judges/J{index:02d}/check-in",
                json={"status": "present", "verifier": "Volunteer 1"},
            )
            assert response.status_code == 200
            assert response.json()["judge"]["assigned_room"] == str(215 + index)

        assigned = [judge["assigned_room"] for judge in client.get("/api/event/setup/judges").json()]
        assert assigned == [str(room) for room in range(216, 226)]
        assert len(set(assigned)) == 10
        rooms = client.get("/api/event/setup/rooms").json()
        by_number = {room["room_number"]: room for room in rooms}
        assert all(by_number[str(room)]["status"] == "judge_assigned" for room in range(216, 226))

        again = client.post(
            "/api/event/setup/judges/J01/check-in",
            json={"status": "present", "verifier": "Volunteer 2"},
        )
        assert again.status_code == 200
        assert again.json()["judge"]["assigned_room"] == "216"
