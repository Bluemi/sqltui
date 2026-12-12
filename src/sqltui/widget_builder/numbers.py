from typing import Literal, TYPE_CHECKING
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Input

from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import FieldLoadDone, FieldValueChanged, WidgetBuilder, split_types

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector


class SimpleNumberWidget(Horizontal):
    DEFAULT_CSS = """
    SimpleNumberWidget Input.invalid {
        border: tall red;
    }
    """

    def __init__(
        self,
        field_info: TuiFieldInfo,
        number_type: Literal["number", "int"] = "number",
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.field_info = field_info
        self.number_type = number_type

    def compose(self) -> ComposeResult:
        value = "" if self.field_info.current_value is None else str(self.field_info.current_value)
        yield Input(value, placeholder=self.field_info.name, id="number_input")

    def _parse(self, value: str) -> int | float:
        stripped = value.strip()
        if not stripped:
            return 0 if self.number_type == "int" else 0.0
        return int(stripped) if self.number_type == "int" else float(stripped)

    @on(Input.Changed, "#number_input")
    def handle_value_change(self, event: Input.Changed) -> None:
        try:
            self.field_info.current_value = self._parse(event.value)
            event.input.remove_class("invalid")
            self.post_message(FieldValueChanged(self.field_info))
        except ValueError:
            event.input.add_class("invalid")

    @on(Input.Submitted, "#number_input")
    def handle_submit(self, event: Input.Submitted) -> None:
        try:
            self.field_info.current_value = self._parse(event.value)
            event.input.remove_class("invalid")
            self.post_message(FieldLoadDone(self.field_info))
        except ValueError:
            event.input.add_class("invalid")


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
