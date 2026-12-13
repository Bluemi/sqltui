"""Tests for :mod:`sqltui.widget_builder.dates`: validators, formatting, ``weekly``."""

from datetime import UTC, date, datetime, time

import pytest

from sqltui.model import FieldConstraints
from sqltui.widget_builder.dates import (
    DateTimeValidator,
    DateValidator,
    TimeValidator,
    _local_tzinfo,
    _parse_datetime,
    format_datetime,
    weekly,
)

# ------------------------------------------------------------------ formatting

def test_format_datetime():
    assert format_datetime(datetime(2026, 12, 12, 9, 30)) == '12.12.2026 09:30'


# ------------------------------------------------------------ _parse_datetime

def test_parse_datetime_keeps_previous_timezone():
    aware = datetime(2026, 12, 12, 9, 30, tzinfo=UTC)
    assert _parse_datetime('12.12.2026 09:30', aware) == aware


def test_parse_datetime_falls_back_to_local_tz():
    # no previous value, or a naive one: the result is aware in the local
    # timezone so it can be committed to columns that require timezone info
    local = _local_tzinfo()
    expected = datetime(2026, 12, 12, 9, 30, tzinfo=local)
    assert _parse_datetime('12.12.2026 09:30', None) == expected
    assert _parse_datetime('12.12.2026 09:30', datetime(2026, 12, 12, 9, 30)) == expected


# ----------------------------------------------------------------- validators

def test_datetime_validator():
    v = DateTimeValidator()
    assert v.validate('12.12.2026 09:30').is_valid
    result = v.validate('nope')
    assert not result.is_valid
    assert any('Expected format' in f.description for f in result.failures)


def test_date_validator():
    v = DateValidator()
    assert v.validate('12.12.2026').is_valid
    assert not v.validate('2026-12-12').is_valid


def test_time_validator():
    v = TimeValidator()
    assert v.validate('09:30').is_valid
    # strptime accepts single-digit hours even though the input template pads them
    assert v.validate('9:30').is_valid
    assert not v.validate('nonsense').is_valid
    assert not v.validate('25:99').is_valid


def test_validators_enforce_constraints():
    v = DateTimeValidator(FieldConstraints(gt=datetime(2026, 6, 1)))
    assert not v.validate('12.05.2026 09:30').is_valid
    assert v.validate('12.06.2026 09:30').is_valid


# --------------------------------------------------------------------- weekly

def test_weekly_static_string_bounds():
    options = weekly(('mon', '9:30'), start='2026-01-01', end='2026-01-31')
    result = options()
    # January 2026: Mondays are the 5th, 12th, 19th, 26th
    assert [d.date() for d in result] == [
        date(2026, 1, 5), date(2026, 1, 12), date(2026, 1, 19), date(2026, 1, 26),
    ]
    assert all((d.hour, d.minute) == (9, 30) for d in result)


def test_weekly_multiple_slots_sorted():
    result = weekly(('fri', '18:00'), ('mon', '09:00'), start='2026-03-02', end='2026-03-13')()
    # March 2026: Mondays 2./9., Fridays 6./13.
    assert [d.date() for d in result] == [
        date(2026, 3, 2), date(2026, 3, 6), date(2026, 3, 9), date(2026, 3, 13),
    ]


def test_weekly_tuple_bounds_and_time_specs():
    result = weekly((3, '10:00'), (3, time(14, 30)), start=(2026, 5, 1), end=(2026, 5, 31))()
    # May 2026: Thursdays are the 7th, 14th, 21st, 28th
    assert [d.date() for d in result] == [
        date(2026, 5, 7), date(2026, 5, 7), date(2026, 5, 14),
        date(2026, 5, 14), date(2026, 5, 21), date(2026, 5, 21),
        date(2026, 5, 28), date(2026, 5, 28),
    ]
    assert all(d.weekday() == 3 for d in result)
    assert result == sorted(result)


def test_weekly_relative_bounds():
    result = weekly(('tue', (10, 0)), start=-1, end=0)()
    assert all(d.weekday() == 1 for d in result)
    assert result == sorted(result)


def test_weekly_requires_slots():
    with pytest.raises(ValueError):
        weekly()


def test_weekly_invalid_day():
    with pytest.raises(ValueError):
        weekly(('someday', '9:00'))
    with pytest.raises(ValueError):
        weekly((7, '9:00'))  # out of range
    with pytest.raises(TypeError):
        weekly((True, '9:00'))


def test_weekly_invalid_time():
    with pytest.raises(ValueError):
        weekly(('mon', '25:99'))
    with pytest.raises(TypeError):
        weekly(('mon', 42))


def test_weekly_bool_bounds_rejected():
    with pytest.raises(TypeError):
        weekly(('mon', '9:00'), start=True)
    with pytest.raises(TypeError):
        weekly(('mon', '9:00'), end=False)


def test_weekly_empty_range():
    # start after end yields no options
    result = weekly(('mon', '9:00'), start='2026-06-10', end='2026-06-01')()
    assert result == []


def test_weekly_callable_is_repeatable():
    options = weekly(('mon', '9:00'), start='2026-01-01', end='2026-01-31')
    assert options() == options()