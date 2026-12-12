from typing import TYPE_CHECKING

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Switch

from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import (
    FieldLoadDone,
    InputBorderMixin,
    WidgetBuilder,
)

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector


class SimpleBoolWidget(InputBorderMixin, Horizontal):
    def __init__(self, field_info: TuiFieldInfo, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._init_border()

    def compose(self) -> ComposeResult:
        yield Switch(value=bool(self.field_info.current_value), id="bool_switch")

    @on(Switch.Changed, "#bool_switch")
    def handle_switch_change(self, event: Switch.Changed) -> None:
        self.field_info.current_value = event.value
        self._refresh_border()
        self.post_message(FieldLoadDone(self.field_info))


class SimpleBoolBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'Edit'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return SimpleBoolWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, bool)
