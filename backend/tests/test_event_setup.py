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
