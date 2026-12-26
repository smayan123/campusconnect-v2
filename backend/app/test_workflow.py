import pytest
from fastapi import HTTPException
from app import main


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATABASE_PATH", tmp_path / "test.db")
    main.initialize_database()
    yield
    main.initialize_database()


def test_unique_ids():
    for factory in (main.next_action_id, main.next_incident_id, main.next_room_change_id):
        ids = {factory() for _ in range(100)}
        assert len(ids) == 100


def test_room_change_requires_approval(db):
    with pytest.raises(HTTPException):
        main.create_room_change(main.RoomChangeCreate(
            team="A", current="1", requested="2", status="Completed"
        ))
    room = main.create_room_change(main.RoomChangeCreate(
        team="A", current="1", requested="2"
    ))
    with pytest.raises(HTTPException):
        main.update_room_change_status(room["id"], main.RoomChangeUpdate(status="Completed"))
    for status in ("Approved", "Notification sent", "Completed"):
        main.update_room_change_status(room["id"], main.RoomChangeUpdate(status=status))
    assert main.get_room_change_records()[0]["status"] == "Completed"


def test_execution_completes_action(db):
    action = main.create_action("team_notification", "Notify team", "Please notify")
    main.update_action_status(action["id"], main.ActionStatusUpdate(status="Approved"))
    result = main.execute_action(action["id"], main.ExecuteActionRequest())
    assert result["action"]["status"] == "Completed"
    assert result["action"]["status_history"][-1]["status"] == "Completed"
    with pytest.raises(HTTPException):
        main.execute_action(action["id"], main.ExecuteActionRequest())
