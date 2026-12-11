from typing import TYPE_CHECKING

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, Widget
from textual.message import Message
from textual.widgets import Button, Label

from ..model import TuiFieldInfo
from .base_widget_builder import FieldLoadDone, WidgetBuilder

if TYPE_CHECKING:
    from .selector import WidgetSelector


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

    def __init__(self, field_info: TuiFieldInfo, displayer: WidgetBuilder, field_loaders: list[WidgetBuilder], selector: WidgetSelector, **kwargs):
        super().__init__(**kwargs)
        self.displayer = displayer
        self.field_info = field_info
        self.field_loaders = field_loaders
        self.custom_builder: WidgetBuilder | None = None
        self.selector = selector

    def compose(self) -> ComposeResult:
        with Vertical():
            with Horizontal():
                yield Label(self.field_info.get_title(), classes='field-name')
                if self.custom_builder is None:
                    for index, field_loader in enumerate(self.field_loaders):
                        yield Button(field_loader.name(), compact=True, id=f'load-btn-{index}', classes='load-btn')
            builder = self.displayer if self.custom_builder is None else self.custom_builder
            yield builder.build_widget(self.field_info, self.selector)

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

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return Label(str(field_info.current_value) + f" (couldn't find a suitable displayer for type {field_info.field_type.__name__})")


def create_display_widget(field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
    field_loaders = [l for l in selector.field_loader if l.can_load(field_info)]
    displayer = next((d for d in selector.displayer if d.can_load(field_info)), None)
    return DisplayFieldWidget(field_info, displayer or FallbackDisplayer(), field_loaders, selector)


class DoneMessage(Message):
    pass


class FieldsInputWidget(Widget):
    def __init__(self, fields: dict[str, TuiFieldInfo], loaders: WidgetSelector):
        super().__init__()
        self.fields = fields
        self.widgets: dict[str, Widget] = {}
        self.loaders = loaders

    def compose(self) -> ComposeResult:
        self.widgets = {name: create_display_widget(field_info, self.loaders) for name, field_info in self.fields.items()}
        yield from self.widgets.values()
        yield Button('Done', id="done_btn")

    @on(Button.Pressed, "#done_btn")
    def handle_done_btn(self, event: Button.Pressed) -> None:
        event.stop()
        self.post_message(DoneMessage())
