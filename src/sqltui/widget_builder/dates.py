import calendar
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, tzinfo
from typing import TYPE_CHECKING, ClassVar

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal
from textual.validation import ValidationResult, Validator
from textual.widget import Widget
from textual.widgets import MaskedInput, RadioButton, RadioSet

from sqltui.model import FieldConstraints, TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import (
    FieldLoadDone,
    FieldValueChanged,
    InputBorderMixin,
    WidgetBuilder,
)

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector

DATETIME_FORMAT = '%d.%m.%Y %H:%M'
TEMPLATE = '09.09.9999 09:09'
DATE_FORMAT = '%d.%m.%Y'
DATE_TEMPLATE = '09.09.9999'
TIME_FORMAT = '%H:%M'
TIME_TEMPLATE = '09:09'

def format_datetime(dt: datetime) -> str:
    return dt.strftime(DATETIME_FORMAT)


def _local_tzinfo() -> tzinfo:
    """The system's local timezone, as a ``tzinfo``."""
    return datetime.now().astimezone().tzinfo


def _parse_datetime(value: str, previous: datetime | None) -> datetime:
    """Parse ``value`` in :data:`DATETIME_FORMAT`, always returning an aware datetime.

    The format carries no timezone information, so plain parsing would produce
    a naive datetime; database columns that require aware datetimes (e.g.
    SQLModel's ``UTCDateTime``) reject those. An aware ``previous`` value keeps
    its timezone; otherwise the local timezone is used as the default.
    """
    parsed = datetime.strptime(value.strip(), DATETIME_FORMAT)
    if isinstance(previous, datetime) and previous.tzinfo is not None:
        return parsed.replace(tzinfo=previous.tzinfo)
    return parsed.replace(tzinfo=_local_tzinfo())

CUSTOM_OPTION = "__custom__"


class DateTimeValidator(Validator):
    """Validates the date format and, optionally, the field's range constraints."""

    def __init__(self, constraints: FieldConstraints | None = None):
        super().__init__()
        self.constraints = constraints or FieldConstraints()

    def validate(self, value: str) -> ValidationResult:
        try:
            parsed = datetime.strptime(value.strip(), DATETIME_FORMAT)
        except ValueError:
            return self.failure(f"Expected format: {DATETIME_FORMAT}")
        error = self.constraints.check(parsed)
        if error is not None:
            return self.failure(error)
        return self.success()


class DateValidator(Validator):
    """Validates the date format and, optionally, the field's range constraints."""

    def __init__(self, constraints: FieldConstraints | None = None):
        super().__init__()
        self.constraints = constraints or FieldConstraints()

    def validate(self, value: str) -> ValidationResult:
        try:
            parsed = datetime.strptime(value.strip(), DATE_FORMAT).date()
        except ValueError:
            return self.failure(f"Expected format: {DATE_FORMAT}")
        error = self.constraints.check(parsed)
        if error is not None:
            return self.failure(error)
        return self.success()


class TimeValidator(Validator):
    """Validates the time format and, optionally, the field's range constraints."""

    def __init__(self, constraints: FieldConstraints | None = None):
        super().__init__()
        self.constraints = constraints or FieldConstraints()

    def validate(self, value: str) -> ValidationResult:
        try:
            parsed = datetime.strptime(value.strip(), TIME_FORMAT).time()
        except ValueError:
            return self.failure(f"Expected format: {TIME_FORMAT}")
        error = self.constraints.check(parsed)
        if error is not None:
            return self.failure(error)
        return self.success()


class VimRadioSet(RadioSet):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("j", "next_button", "Next", show=False),
        Binding("k", "previous_button", "Previous", show=False),
    ]


def _format_option(dt: datetime) -> str:
    return dt.strftime(f"%a {DATETIME_FORMAT}")


class SelectDateWidget(InputBorderMixin, Horizontal):
    DEFAULT_CSS = """
    SelectDateWidget {
        height: auto;
    }
    """

    def __init__(
        self,
        field_info: TuiFieldInfo,
        date_options: Callable[[], list[datetime]],
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.field_info = field_info
        self.date_options = date_options
        self._options: list[datetime | None] = []
        self._input_invalid = False
        self._init_border()

    def _make_input(self) -> MaskedInput:
        initial = (
            self.field_info.current_value.strftime(DATETIME_FORMAT)
            if self.field_info.current_value
            else ""
        )
        return MaskedInput(
            value=initial,
            template=TEMPLATE,
            validators=[DateTimeValidator(self.field_info.constraints)],
            id="date_input",
        )

    def compose(self) -> ComposeResult:
        # drop generated options that violate the field's range constraints
        constraints = self.field_info.constraints
        options = [dt for dt in self.date_options() if constraints.check(dt) is None]
        current = self.field_info.current_value
        buttons: list[RadioButton] = []
        self._options = []

        if current is not None and current not in options:
            self._options.append(current)
            buttons.append(
                RadioButton(f"{_format_option(current)} -- current date", value=True)
            )

        for dt in options:
            self._options.append(dt)
            buttons.append(RadioButton(_format_option(dt), value=(dt == current)))

        self._options.append(None)
        buttons.append(RadioButton("Custom"))

        yield VimRadioSet(*buttons, id="date_radio")

    @on(RadioSet.Changed, "#date_radio")
    def handle_radio_change(self, event: RadioSet.Changed) -> None:
        selected = self._options[event.radio_set.pressed_index]
        if selected is None:
            event.radio_set.remove()
            date_input = self._make_input()
            self.mount(date_input)
            self.call_after_refresh(date_input.focus)
        else:
            self.field_info.current_value = selected
            self._refresh_border()
            self.post_message(FieldLoadDone(self.field_info))

    def _is_input_valid(self) -> bool:
        # a partially typed (template-invalid) date keeps the previous value,
        # so the input's own validity must be checked as well
        return not self._input_invalid and self.field_info.is_valid

    def _has_input_error(self) -> bool:
        return self._input_invalid

    @on(MaskedInput.Changed, "#date_input")
    def handle_input_change(self, event: MaskedInput.Changed) -> None:
        result = event.validation_result
        self._input_invalid = bool(result and not result.is_valid)
        if result and result.is_valid:
            self.field_info.current_value = _parse_datetime(
                event.value, self.field_info.current_value
            )
            self.post_message(FieldLoadDone(self.field_info))
        self._refresh_border()


class SelectDateBuilder(WidgetBuilder):
    def __init__(self, options: Callable[[], list[datetime]]):
        super().__init__()
        self.options = options

    def name(self) -> str:
        return 'Choose'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return SelectDateWidget(field_info, date_options=self.options)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, datetime)


class SimpleDateTimeWidget(InputBorderMixin, Horizontal):
    DEFAULT_CSS = """
    SimpleDateTimeWidget {
        height: auto;
    }
    """

    def __init__(self, field_info: TuiFieldInfo, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._input_invalid = False
        self._init_border()

    def compose(self) -> ComposeResult:
        current: datetime | None = self.field_info.current_value
        initial = current.strftime(DATETIME_FORMAT) if current else ""
        yield MaskedInput(
            value=initial,
            template=TEMPLATE,
            validators=[DateTimeValidator(self.field_info.constraints)],
            id="date_input",
        )

    def _is_input_valid(self) -> bool:
        # a partially typed (template-invalid) date keeps the previous value,
        # so the input's own validity must be checked as well
        return not self._input_invalid and self.field_info.is_valid

    def _has_input_error(self) -> bool:
        return self._input_invalid

    @on(MaskedInput.Changed, "#date_input")
    def handle_date_change(self, event: MaskedInput.Changed) -> None:
        result = event.validation_result
        self._input_invalid = bool(result and not result.is_valid)
        if result and result.is_valid:
            self.field_info.current_value = _parse_datetime(
                event.value, self.field_info.current_value
            )
            self.post_message(FieldValueChanged(self.field_info))
        self._refresh_border()


class SimpleDateTimeBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'DateTime'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return SimpleDateTimeWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, datetime)


class SimpleDateWidget(InputBorderMixin, Horizontal):
    DEFAULT_CSS = """
    SimpleDateWidget {
        height: auto;
    }
    """

    def __init__(self, field_info: TuiFieldInfo, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._input_invalid = False
        self._init_border()

    def compose(self) -> ComposeResult:
        current: date | None = self.field_info.current_value
        initial = current.strftime(DATE_FORMAT) if current is not None else ""
        yield MaskedInput(
            value=initial,
            template=DATE_TEMPLATE,
            validators=[DateValidator(self.field_info.constraints)],
            id="date_input",
        )

    def _is_input_valid(self) -> bool:
        # a partially typed (template-invalid) date keeps the previous value,
        # so the input's own validity must be checked as well
        return not self._input_invalid and self.field_info.is_valid

    def _has_input_error(self) -> bool:
        return self._input_invalid

    @on(MaskedInput.Changed, "#date_input")
    def handle_date_change(self, event: MaskedInput.Changed) -> None:
        result = event.validation_result
        self._input_invalid = bool(result and not result.is_valid)
        if result and result.is_valid:
            self.field_info.current_value = datetime.strptime(event.value.strip(), DATE_FORMAT).date()
            self.post_message(FieldValueChanged(self.field_info))
        self._refresh_border()


class SimpleDateBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'Date'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return SimpleDateWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, date)


class SimpleTimeWidget(InputBorderMixin, Horizontal):
    DEFAULT_CSS = """
    SimpleTimeWidget {
        height: auto;
    }
    """

    def __init__(self, field_info: TuiFieldInfo, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._input_invalid = False
        self._init_border()

    def compose(self) -> ComposeResult:
        current: time | None = self.field_info.current_value
        # 'is not None': time(0, 0) is falsy but still a valid value
        initial = current.strftime(TIME_FORMAT) if current is not None else ""
        yield MaskedInput(
            value=initial,
            template=TIME_TEMPLATE,
            validators=[TimeValidator(self.field_info.constraints)],
            id="date_input",
        )

    def _is_input_valid(self) -> bool:
        # a partially typed (template-invalid) time keeps the previous value,
        # so the input's own validity must be checked as well
        return not self._input_invalid and self.field_info.is_valid

    def _has_input_error(self) -> bool:
        return self._input_invalid

    @on(MaskedInput.Changed, "#date_input")
    def handle_time_change(self, event: MaskedInput.Changed) -> None:
        result = event.validation_result
        self._input_invalid = bool(result and not result.is_valid)
        if result and result.is_valid:
            self.field_info.current_value = datetime.strptime(event.value.strip(), TIME_FORMAT).time()
            self.post_message(FieldValueChanged(self.field_info))
        self._refresh_border()


class SimpleTimeBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'Time'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return SimpleTimeWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, time)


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
