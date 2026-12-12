from typing import TYPE_CHECKING, Literal

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.validation import ValidationResult, Validator
from textual.widget import Widget
from textual.widgets import Input

from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import (
    FieldLoadDone,
    FieldValueChanged,
    InputBorderMixin,
    WidgetBuilder,
    split_types,
)

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector


class NumberConstraintValidator(Validator):
    """Rejects numbers that do not parse or violate the field's constraints."""

    def __init__(self, field_info: TuiFieldInfo, number_type: Literal["number", "int"]):
        super().__init__()
        self.field_info = field_info
        self.number_type = number_type

    def validate(self, value: str) -> ValidationResult:
        stripped = value.strip()
        if not stripped:
            return self.success()
        try:
            parsed = int(stripped) if self.number_type == "int" else float(stripped)
        except ValueError:
            expected = "an integer" if self.number_type == "int" else "a number"
            return self.failure(f"Expected {expected}")
        error = self.field_info.constraints.check(parsed)
        if error is not None:
            return self.failure(error)
        return self.success()


class SimpleNumberWidget(InputBorderMixin, Horizontal):
    def __init__(
        self,
        field_info: TuiFieldInfo,
        number_type: Literal["number", "int"] = "number",
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.field_info = field_info
        self.number_type = number_type
        self._parse_error = False
        self._init_border()

    def compose(self) -> ComposeResult:
        value = "" if self.field_info.current_value is None else str(self.field_info.current_value)
        yield Input(
            value,
            placeholder=self.field_info.name,
            id="number_input",
            validators=[NumberConstraintValidator(self.field_info, self.number_type)],
        )

    def _parse(self, value: str) -> int | float | None:
        stripped = value.strip()
        if not stripped:
            return None
        return int(stripped) if self.number_type == "int" else float(stripped)

    def _is_input_valid(self) -> bool:
        return not self._parse_error and self.field_info.is_valid

    def _has_input_error(self) -> bool:
        return self._parse_error

    @on(Input.Changed, "#number_input")
    def handle_value_change(self, event: Input.Changed) -> None:
        try:
            self.field_info.current_value = self._parse(event.value)
            self._parse_error = False
            self.post_message(FieldValueChanged(self.field_info))
        except ValueError:
            self._parse_error = True
        self._refresh_border()

    @on(Input.Submitted, "#number_input")
    def handle_submit(self, event: Input.Submitted) -> None:
        try:
            self.field_info.current_value = self._parse(event.value)
            self._parse_error = False
            self.post_message(FieldLoadDone(self.field_info))
        except ValueError:
            self._parse_error = True
        self._refresh_border()


class SimpleNumberBuilder(WidgetBuilder):
    def __init__(self, number_type: Literal["number", "int"] = "number"):
        self.number_type: Literal["number", "int"] = number_type

    def name(self) -> str:
        return 'Edit'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        number_type = 'number' if float in split_types(field_info.field_type) else 'int'
        return SimpleNumberWidget(field_info, number_type)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        number_types: set[type] = {float, int}
        return self.can_load_type(field_info, int if self.number_type == "int" else number_types)
