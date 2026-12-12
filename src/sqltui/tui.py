from textual import on
from textual.app import App, ComposeResult

from .model import TuiFieldInfo
from .widget_builder.fields import (
    CancelMessage,
    DisplayFieldWidget,
    DoneMessage,
    FallbackDisplayer,
    FieldsInputWidget,
    create_display_widget,
)
from .widget_builder.selector import WidgetSelector

__all__ = [
    'CancelMessage',
    'DisplayFieldWidget',
    'DoneMessage',
    'FallbackDisplayer',
    'FieldInputApp',
    'FieldsInputWidget',
    'create_display_widget',
]


class FieldInputApp[T](App[T]):
    def __init__(self, fields: dict[str, TuiFieldInfo], loaders: WidgetSelector):
        super().__init__()
        self.root = FieldsInputWidget(fields, loaders)
        self.cancelled = False

    def compose(self) -> ComposeResult:
        yield self.root

    @on(DoneMessage)
    def handle_done_message(self, _message: DoneMessage):
        self.exit()

    @on(CancelMessage)
    def handle_cancel_message(self, _message: CancelMessage):
        self.cancelled = True
        self.exit()
