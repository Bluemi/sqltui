from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, Widget
from textual.widgets import Button, Label, Rule

from .model import TuiFieldInfo
from .widget_builder.base_widget_builder import WidgetBuilder, FieldLoadDone
from .widget_builder.selector import WidgetSelector


class DisplayFieldWidget(Widget):
    DEFAULT_CSS = """
        DisplayFieldWidget,
        DisplayFieldWidget Vertical,
        DisplayFieldWidget Horizontal {
            height: auto;
        }
        Label.field-name {
            height: auto;
            padding: 0 2;
            background: #aabbff;
            color: #1e293b;
            text-style: bold;
            text-wrap: nowrap;
        }
        """

    def __init__(self, field_info: TuiFieldInfo, displayer: WidgetBuilder, field_loaders: list[WidgetBuilder], **kwargs):
        super().__init__(**kwargs)
        self.displayer = displayer
        self.field_info = field_info
        self.field_loaders = field_loaders
        self.custom_builder: WidgetBuilder | None = None

    def compose(self) -> ComposeResult:
        with Vertical():
            with Horizontal():
                yield Label(self.field_info.name, classes='field-name')
                if self.custom_builder is None:
                    for index, field_loader in enumerate(self.field_loaders):
                        yield Button(field_loader.name(), compact=True, id=f'load-btn-{index}', classes='load-btn')
            if self.custom_builder is None:
                yield self.displayer.build_widget(self.field_info)
            else:
                yield self.custom_builder.build_widget(self.field_info)
            yield Rule()

    @on(Button.Pressed, ".load-btn")
    def handle_load_btn(self, event: Button.Pressed) -> None:
        loader_index = int((event.button.id or '').removeprefix("load-btn-"))
        self.custom_builder = self.field_loaders[loader_index]
        self.refresh(recompose=True)

    @on(FieldLoadDone)
    def handle_field_update(self, _event: FieldLoadDone) -> None:
        self.custom_builder = None
        self.refresh(recompose=True)


class FallbackDisplayer(WidgetBuilder):
    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return True

    def name(self) -> str:
        return 'Fallback Displayer'

    def build_widget(self, field_info: TuiFieldInfo) -> Widget:
        return Label(str(field_info.current_value) + f" (couldn't find a suitable displayer for type {field_info.field_type.__name__})")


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
