from typing import Any

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, Widget
from textual.widgets import Button, Label

from .widget_builder.base_widget_builder import WidgetBuilder
from .widget_builder.selector import WidgetSelector
from .model import TuiFieldInfo


class DisplayFieldWidget(Widget):
    DEFAULT_CSS = """
        DisplayFieldWidget,
        DisplayFieldWidget Vertical,
        DisplayFieldWidget Horizontal {
            height: auto;
        }
        """

    def __init__(self, field_info: TuiFieldInfo, displayer: WidgetBuilder, field_loaders: list[WidgetBuilder], **kwargs):
        super().__init__(**kwargs)
        self.displayer = displayer
        self.field_info = field_info
        self.field_loaders = field_loaders

    def compose(self) -> ComposeResult:
        with Vertical():
            with Horizontal():
                yield Label(self.field_info.name)
                for field_loader in self.field_loaders:
                    yield Button(field_loader.name(), compact=True)
            yield self.displayer.build_input_widget(self.field_info)


class FallbackDisplayer(WidgetBuilder):
    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return True

    def name(self) -> str:
        return 'Fallback Displayer'

    def build_input_widget(self, field_info: TuiFieldInfo) -> Widget:
        return Label(str(field_info.current_value))


def create_display_widget(field_info: TuiFieldInfo, loaders: WidgetSelector) -> Widget:
    field_loaders = [l for l in loaders.field_loader if l.can_load(field_info)]
    displayer = next((d for d in loaders.displayer if d.can_load(field_info)), None)
    return DisplayFieldWidget(field_info, displayer or FallbackDisplayer(), field_loaders)


class FieldsInputWidget(Widget):
    def __init__(self, fields: dict[str, TuiFieldInfo], loaders: WidgetSelector):
        super().__init__()
        self.fields = fields
        self.widgets: dict[str, Widget] = {}
        self.loaders = loaders

    def compose(self) -> ComposeResult:
        self.widgets = {name: create_display_widget(field_info, self.loaders) for name, field_info in self.fields.items()}
        yield from self.widgets.values()

    '''
    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "submit":
            result = self.root_form.get_values()
            if result is not None:
                self.exit(result)
    '''


class FieldInputApp[T](App[T]):
    def __init__(self, fields: dict[str, TuiFieldInfo], loaders: WidgetSelector):
        super().__init__()
        self.root = FieldsInputWidget(fields, loaders)

    def compose(self) -> ComposeResult:
        yield self.root
