from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, Widget
from textual.message import Message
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

    def __init__(self, field_info: TuiFieldInfo, displayer: WidgetBuilder, field_loaders: list[WidgetBuilder], selector: WidgetSelector, **kwargs):
        super().__init__(**kwargs)
        self.displayer = displayer
        self.field_info = field_info
        self.field_loaders = field_loaders
        self.custom_builder: WidgetBuilder | None = None
        self._value_widget: Widget | None = None
        self.selector = selector

    def compose(self) -> ComposeResult:
        with Vertical():
            with Horizontal():
                yield Label(self.field_info.get_title(), classes='field-name')
                if self.custom_builder is None:
                    for index, field_loader in enumerate(self.field_loaders):
                        yield Button(field_loader.name(), compact=True, id=f'load-btn-{index}', classes='load-btn')
            builder = self.displayer if self.custom_builder is None else self.custom_builder
            value_widget = builder.build_widget(self.field_info, self.selector)
            self._value_widget = value_widget
            yield value_widget

    def _focus_is_inside(self) -> bool:
        focused = self.screen.focused
        return focused is not None and self in focused.ancestors_with_self

    def _focus_value_widget(self) -> None:
        # Prefer something in the newly built value widget. If it has nothing
        # focusable (e.g. a Label fallback), keep focus within this field by
        # falling back to the first focusable descendant (usually a load button).
        widgets = self._value_widget.walk_children(with_self=True) if self._value_widget else []
        widgets += self.walk_children(with_self=True)
        for node in widgets:
            if isinstance(node, Widget) and node.focusable:
                node.focus()
                return

    def _show_builder(self, builder: WidgetBuilder | None) -> None:
        # Re-composing destroys the currently focused widget, which makes Textual
        # move focus to an arbitrary other widget. Remember whether focus was in
        # this field and restore it on the newly built value widget afterwards.
        keep_focus = self._focus_is_inside()
        self.custom_builder = builder
        self.refresh(recompose=True)
        if keep_focus:
            self.call_after_refresh(self._focus_value_widget)

    @on(Button.Pressed, ".load-btn")
    def handle_load_btn(self, event: Button.Pressed) -> None:
        loader_index = int((event.button.id or '').removeprefix("load-btn-"))
        self._show_builder(self.field_loaders[loader_index])

    @on(FieldLoadDone)
    def handle_field_update(self, _event: FieldLoadDone) -> None:
        # Displayers also emit FieldLoadDone (e.g. switches and number inputs) to
        # signal that their value changed. There is no loader to dismiss in that
        # case, and re-composing would needlessly rebuild the focused widget.
        if self.custom_builder is None:
            return
        self._show_builder(None)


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
        yield Rule()
        yield Button('Done', id="done_btn")

    @on(Button.Pressed, "#done_btn")
    def handle_done_btn(self, _event: Button.Pressed) -> None:
        self.post_message(DoneMessage())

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

    @on(DoneMessage)
    def handle_done_message(self, _message: DoneMessage):
        self.exit()
