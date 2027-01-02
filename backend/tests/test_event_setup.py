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


def test_judge_self_checkin_link_is_private_single_use_and_requires_volunteer_verification(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    from conftest import configure_test_auth, login_test_client

    database_path = tmp_path / "judge-self-checkin.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        generated = client.post("/api/event/setup/judges/J01/check-in-link")
        assert generated.status_code == 200
        token = generated.json()["token"]
        assert len(token) >= 32

        public_view = client.get(f"/api/public/judge-check-in/{token}")
        assert public_view.status_code == 200
        assert public_view.json()["judge_id"] == "J01"
        assert public_view.json()["judge_name"] == "Khozema Shipchandler"
        assert public_view.json()["submitted"] is False

        submitted = client.post(
            f"/api/public/judge-check-in/{token}",
            json={"note": "Arrived at the main entrance"},
        )
        assert submitted.status_code == 200
        assert "volunteer will verify" in submitted.json()["message"].lower()

        duplicate = client.post(f"/api/public/judge-check-in/{token}", json={"note": ""})
        assert duplicate.status_code == 409

        judge = next(item for item in client.get("/api/event/setup/judges").json() if item["id"] == "J01")
        assert judge["self_check_in_submitted_at"] is not None
        assert judge["check_in_status"] == "unchecked"
        assert judge["assigned_room"] is None

        verified = client.post(
            "/api/event/setup/judges/J01/check-in",
            json={"status": "present", "verifier": "Volunteer 1"},
        )
        assert verified.status_code == 200
        assert verified.json()["judge"]["assigned_room"] == "216"

        regenerated = client.post("/api/event/setup/judges/J01/check-in-link")
        assert regenerated.status_code == 200
        invalidated = client.get(f"/api/public/judge-check-in/{token}")
        assert invalidated.status_code == 404


def test_judge_self_checkin_link_requires_authentication_for_generation(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    from conftest import configure_test_auth

    database_path = tmp_path / "judge-self-checkin-auth.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        denied = client.post("/api/event/setup/judges/J01/check-in-link")
        assert denied.status_code in {401, 403}

def test_duplicate_active_hospitality_request_is_rejected_but_completed_request_can_repeat(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    from conftest import configure_test_auth, login_test_client

    database_path = tmp_path / "hospitality-dedupe.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    payload = {
        "requester_type": "participant",
        "requester_id": "T01-P02",
        "team_id": "TEAM-01",
        "category": "water",
        "item": "Drinking water",
        "quantity": 1,
    }
    with TestClient(main.app) as client:
        login_test_client(client)
        first = client.post("/api/event/setup/hospitality/requests", json=payload)
        assert first.status_code == 200
        duplicate = client.post("/api/event/setup/hospitality/requests", json=payload)
        assert duplicate.status_code == 409

        rejected = client.post(
            f"/api/event/setup/hospitality/requests/{first.json()['id']}/decision",
            json={"status": "rejected", "organizer": "Organizer"},
        )
        assert rejected.status_code == 200
        retry = client.post("/api/event/setup/hospitality/requests", json=payload)
        assert retry.status_code == 200




def test_volunteer_directory_create_list_and_delete(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from conftest import configure_test_auth, login_test_client

    database_path = tmp_path / "volunteers.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)

    with TestClient(main.app) as client:
        login_test_client(client)
        created = client.post(
            "/api/event/setup/volunteers",
            json={"name": "Aarav Volunteer", "role": "Check-in desk", "phone": "+919876543210"},
        )
        assert created.status_code == 200
        volunteer = created.json()
        assert volunteer["name"] == "Aarav Volunteer"
        assert volunteer["role"] == "Check-in desk"
        assert volunteer["phone"] == "+919876543210"

        listed = client.get("/api/event/setup/volunteers")
        assert listed.status_code == 200
        assert any(item["id"] == volunteer["id"] for item in listed.json())

        deleted = client.delete(f"/api/event/setup/volunteers/{volunteer['id']}")
        assert deleted.status_code == 200
        assert all(item["id"] != volunteer["id"] for item in client.get("/api/event/setup/volunteers").json())

        missing = client.delete(f"/api/event/setup/volunteers/{volunteer['id']}")
        assert missing.status_code == 404



def test_organizer_contact_directory_is_editable_and_persistent(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from conftest import configure_test_auth, login_test_client

    database_path = tmp_path / "organizer-contacts.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        contacts = client.get("/api/event/setup/contacts")
        assert contacts.status_code == 200
        assert len(contacts.json()) == 10

        updated = client.put(
            "/api/event/setup/contacts/ORGANIZER-01",
            json={
                "name": "Event Control Desk",
                "role": "Incident escalation",
                "phone": "+919876543210",
                "email": "control@example.org",
            },
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Event Control Desk"
        assert updated.json()["role"] == "Incident escalation"

        refreshed = client.get("/api/event/setup/contacts").json()
        saved = next(item for item in refreshed if item["id"] == "ORGANIZER-01")
        assert saved["phone"] == "+919876543210"
        assert saved["email"] == "control@example.org"

        missing = client.put(
            "/api/event/setup/contacts/UNKNOWN",
            json={"name": "Nobody", "role": "Unknown"},
        )
        assert missing.status_code == 404



def test_judge_reminder_queue_is_deduplicated_and_in_app_only(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    from conftest import configure_test_auth, login_test_client

    database_path = tmp_path / "judge-reminders.db"
    password = configure_test_auth(monkeypatch, database_path)
    monkeypatch.setenv("CAMPUSCONNECT_TEST_PASSWORD", password)
    event_setup.seed_foundation()

    with TestClient(main.app) as client:
        login_test_client(client)
        first = client.post("/api/event/setup/judges/reminders/queue")
        assert first.status_code == 200
        payload = first.json()
        assert payload["queued"] == 10
        assert payload["interval_minutes"] == 20
        assert payload["delivery"] == "in_app_simulation_only"
        assert all(item["kind"] == "judge_reminder" for item in payload["notifications"])

        second = client.post("/api/event/setup/judges/reminders/queue")
        assert second.status_code == 200
        assert second.json()["queued"] == 0

        listed = client.get("/api/event/setup/notifications").json()
        reminders = [item for item in listed if item.get("kind") == "judge_reminder"]
        assert len(reminders) == 10
