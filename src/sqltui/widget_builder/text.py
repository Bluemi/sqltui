from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Input

from sqltui.widget_builder.base_widget_builder import WidgetBuilder
from sqltui.model import TuiFieldInfo


class SimpleTextWidget(Horizontal):
    def __init__(self, field_info: TuiFieldInfo, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info

    def compose(self) -> ComposeResult:
        yield Input(self.field_info.current_value or '', placeholder=self.field_info.name, id='text_input')

    @on(Input.Changed, "#text_input")
    def handle_name_change(self, event: Input.Changed) -> None:
        self.field_info.current_value = event.value


class SimpleTextBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'Edit'

    def build_input_widget(self, field_info: TuiFieldInfo) -> Widget:
        return SimpleTextWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return field_info.field_type == str
