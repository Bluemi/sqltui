from typing import Any, Dict, List

from textual.app import App, ComposeResult
from textual.containers import Widget, Horizontal, Vertical
from textual.widgets import Button, Label

from .loaders.baseloader import FieldLoader
from .model import TuiFieldInfo


class DisplayFieldWidget(Widget):
    DEFAULT_CSS = """
        DisplayFieldWidget,
        DisplayFieldWidget Vertical,
        DisplayFieldWidget Horizontal {
            height: auto;
        }
        """

    def __init__(self, field_info: TuiFieldInfo, field_loaders: List[FieldLoader], **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self.field_loaders = field_loaders

    def compose(self) -> ComposeResult:
        with Vertical():
            with Horizontal():
                yield Label(self.field_info.name)
                for field_loader in self.field_loaders:
                    yield Button(field_loader.name(), compact=True)
            yield Label(str(self.field_info.current_value))


def create_display_widget(field_info: TuiFieldInfo, loaders: List[FieldLoader]) -> Widget:
    field_loaders = [l for l in loaders if l.can_load(field_info)]
    return DisplayFieldWidget(field_info, field_loaders)


class FieldInputApp(App[Dict[str, Any]]):
    def __init__(self, fields: Dict[str, TuiFieldInfo], loaders: List[FieldLoader]):
        super().__init__()
        self.fields = fields
        self.widgets: Dict[str, Widget] = {}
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
