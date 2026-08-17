from src.duration import parse_duration


def test_hours_and_minutes():
    assert parse_duration("2h30m") == 9000


def test_minutes_only():
    assert parse_duration("45m") == 2700


def test_hours_only():
    assert parse_duration("1h") == 3600


def test_seconds_only():
    assert parse_duration("90s") == 90


def test_all_three_units():
    assert parse_duration("1h2m3s") == 3723


def test_empty_string_is_zero():
    assert parse_duration("") == 0
