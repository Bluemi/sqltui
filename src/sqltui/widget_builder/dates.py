import calendar
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

DATETIME_FORMAT = '%d.%m.%Y %H:%M'

def format_datetime(dt: datetime) -> str:
    return dt.strftime(DATETIME_FORMAT)


type DaySpec = calendar.Day | int | str
type TimeSpec = time | tuple[int, int] | str
type Slot = tuple[DaySpec, TimeSpec]
type BoundSpec = int | date | tuple[int, int, int] | str

_DAY_MAP: dict[str, int] = {
    "mo": 0, "mon": 0, "monday": 0,
    "tu": 1, "tue": 1, "tuesday": 1,
    "we": 2, "wed": 2, "wednesday": 2,
    "th": 3, "thu": 3, "thursday": 3,
    "fr": 4, "fri": 4, "friday": 4,
    "sa": 5, "sat": 5, "saturday": 5,
    "su": 6, "sun": 6, "sunday": 6,
}


def _parse_day(day: DaySpec) -> int:
    if isinstance(day, bool):
        raise TypeError(f"Invalid day: {day!r}")
    if isinstance(day, int):
        if 0 <= day <= 6:
            return int(day)
        raise ValueError(f"Day integer must be between 0 (Monday) and 6 (Sunday), got {day}")
    if isinstance(day, str):
        key = day.strip().lower()
        if key in _DAY_MAP:
            return _DAY_MAP[key]
        raise ValueError(f"Unknown weekday string: {day!r}")
    # noinspection unreachable-code
    raise TypeError(f"Unsupported day type: {type(day).__name__}")


def _parse_time(t: TimeSpec) -> time:
    if isinstance(t, time):
        return t
    if isinstance(t, tuple) and len(t) == 2:
        return time(t[0], t[1])
    if isinstance(t, str):
        parts = t.strip().split(":")
        if len(parts) in (2, 3):
            return time(*(int(p) for p in parts))
        raise ValueError(f"Invalid time string: {t!r} (expected 'H:MM' or 'H:MM:SS')")
    raise TypeError(f"Unsupported time type: {type(t).__name__}")


def _parse_static_bound(bound: date | tuple[int, int, int] | str, *, is_end: bool) -> datetime:
    if isinstance(bound, datetime):
        return bound
    if isinstance(bound, date):
        d = bound
    elif isinstance(bound, tuple) and len(bound) == 3:
        d = date(*bound)
    elif isinstance(bound, str):
        d = date.fromisoformat(bound)
    else:
        raise TypeError(f"Unsupported bound type: {type(bound).__name__}")
    return datetime.combine(d, time.max if is_end else time.min)


def weekly(
    *slots: Slot,
    start: BoundSpec = -5,
    end: BoundSpec = 5,
) -> Callable[[], list[datetime]]:
    """Create a callable that generates weekly datetimes within a date range.

    Args:
        *slots: One or more ``(day, time)`` tuples defining weekly occurrences.
            - ``day``: ``calendar.Day``, ``int`` (0=Monday ... 6=Sunday), or ``str``
              (e.g. ``"monday"``, ``"mon"``, ``"mo"``, case-insensitive).
            - ``time``: ``datetime.time``, ``(hour, minute)`` tuple, or ``str``
              (e.g. ``"9:30"``).
        start: Inclusive lower bound (default: ``-5``). Can be:
            - ``int``: relative week offset from ``datetime.now()`` using exact
              ``timedelta(weeks=start)``.
            - ``date`` / ``datetime``, ``(year, month, day)`` tuple, or ISO string
              (``"YYYY-MM-DD"``).
        end: Inclusive upper bound (default: ``5``). Same formats as ``start``.

    Returns:
        A zero-argument callable returning a sorted list of matching ``datetime``
        objects. Relative ``int`` bounds are evaluated each time the callable is
        invoked.

    Raises:
        ValueError: If no slots are provided or any slot/bound value is invalid.
        TypeError: If any argument has an unsupported type.
    """
    if not slots:
        raise ValueError("At least one (day, time) slot must be provided.")

    parsed_slots: list[tuple[int, time]] = [
        (_parse_day(day), _parse_time(t)) for day, t in slots
    ]

    if isinstance(start, bool) or isinstance(end, bool):
        raise TypeError("Bounds cannot be boolean values.")

    static_start = None if isinstance(start, int) else _parse_static_bound(start, is_end=False)
    static_end = None if isinstance(end, int) else _parse_static_bound(end, is_end=True)

    def _generate() -> list[datetime]:
        now = datetime.now()
        # noinspection bad-argument-type
        start_dt = now + timedelta(weeks=start) if static_start is None else static_start
        # noinspection bad-argument-type
        end_dt = now + timedelta(weeks=end) if static_end is None else static_end

        if start_dt > end_dt:
            return []

        results: list[datetime] = []
        for weekday, slot_time in parsed_slots:
            days_ahead = (weekday - start_dt.weekday()) % 7
            current = datetime.combine(start_dt.date() + timedelta(days=days_ahead), slot_time)
            if current < start_dt:
                current += timedelta(weeks=1)

            while current <= end_dt:
                results.append(current)
                current += timedelta(weeks=1)

        results.sort()
        return results

    return _generate
