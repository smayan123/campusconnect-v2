from app.event_intelligence import parse_eta_minutes


def test_eta_hours_and_minutes():
    assert parse_eta_minutes("1 hour 30 minutes") == 90


def test_eta_decimal_hours():
    assert parse_eta_minutes("1.5 hours") == 90


def test_eta_spoken_number():
    assert parse_eta_minutes("twenty minutes") == 20


def test_eta_does_not_treat_room_number_as_minutes():
    assert parse_eta_minutes("Room 204") is None


def test_eta_rejects_seconds():
    assert parse_eta_minutes("30 seconds") is None


def test_eta_requires_unit_or_context():
    assert parse_eta_minutes("204") is None
    assert parse_eta_minutes("in 25") == 25
