from textual import on
from textual.app import App, ComposeResult
from sqlmodel import SQLModel

from .model import TuiFieldInfo, get_class_fields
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
    'build',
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


def build[T: SQLModel](
        cls_or_instance: type[T] | T,
        selector: WidgetSelector | None = None,
) -> T | None:
    """Render an interactive form for ``cls_or_instance`` and return the result.

    Returns the edited instance (values written back for instances, a new
    instance constructed from the collected values for classes), or ``None``
    when the user cancels.
    """
    selector = selector or WidgetSelector.default()

    field_infos = get_class_fields(cls_or_instance, '')

    app = FieldInputApp(field_infos, selector)
    app.run(headless=False)

    if app.cancelled:
        return None

    if isinstance(cls_or_instance, SQLModel):
        for name, field_info in field_infos.items():
            setattr(cls_or_instance, name, field_info.current_value)
    else:
        data = {name: field_info.current_value for name, field_info in field_infos.items()}
        cls_or_instance = cls_or_instance(**data)

    return cls_or_instance
