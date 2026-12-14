from typing import TYPE_CHECKING

from textual import on
from textual.app import ComposeResult
from textual.containers import (
    HorizontalGroup,
    Vertical,
    VerticalScroll,
    Widget,
)
from textual.message import Message
from textual.widgets import Button, Label, Static

from ..model import TuiFieldInfo
from .base_widget_builder import FieldLoadDone, FieldValueChanged, WidgetBuilder

if TYPE_CHECKING:
    from .selector import WidgetSelector


class DisplayFieldWidget(Widget):
    DEFAULT_CSS = """
        DisplayFieldWidget,
        DisplayFieldWidget Vertical,
        /* value widgets that subclass Horizontal (number/bool inputs, ...)
           default to height 1fr; keep them at content height */
        DisplayFieldWidget Horizontal {
            height: auto;
        }
        /* one blank line between fields */
        DisplayFieldWidget {
            margin-bottom: 1;
        }
        Label.field-name {
            height: auto;
            padding: 0 2;
            background: #aabbff;
            color: #1e293b;
            text-style: bold;
            text-wrap: nowrap;
        }
        /* loader buttons sit below the displayer; amber to stand out from
           the blue field labels. The Button.load-btn specificity is needed
           to beat the theme's Button.-style-default rules; compact buttons
           force border: none, so these render as solid chips. */
        DisplayFieldWidget HorizontalGroup {
            height: auto;
            margin-top: 1;
        }
        DisplayFieldWidget Button.load-btn {
            margin-right: 1;
            background: #e5b567;
            color: #1e293b;
            text-style: bold;
        }
        DisplayFieldWidget Button.load-btn:hover {
            background: #f2c97e;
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
            yield Label(self.field_info.get_title(), classes='field-name')
            builder = self.custom_builder or self.displayer
            value_widget = builder.build_widget(self.field_info, self.selector)
            self._value_widget = value_widget
            yield value_widget
            if self.custom_builder is None and self.field_loaders:
                with HorizontalGroup():
                    for index, field_loader in enumerate(self.field_loaders):
                        yield Button(field_loader.name(), compact=True, id=f'load-btn-{index}', classes='load-btn')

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


class CancelMessage(Message):
    pass


class FieldsInputWidget(VerticalScroll):
    DEFAULT_CSS = """
        FieldsInputWidget {
            padding: 1 2;
        }

        /* --- form header --- */
        /* child combinator: every form styles its own title, nested sub-forms
           included (DEFAULT_CSS rules are global in Textual) */
        FieldsInputWidget > .form-title {
            text-style: bold;
            text-wrap: nowrap;
            text-overflow: ellipsis;
            margin-bottom: 1;
        }

        /* --- three-state input borders (see InputBorderMixin) --- */
        FieldsInputWidget .field-border.field-untouched TextArea,
        FieldsInputWidget .field-border.field-untouched Input,
        FieldsInputWidget .field-border.field-untouched MaskedInput,
        FieldsInputWidget .field-border.field-untouched Switch,
        FieldsInputWidget .field-border.field-untouched RadioSet {
            border: tall #35476b;
        }
        FieldsInputWidget .field-border.field-valid TextArea,
        FieldsInputWidget .field-border.field-valid Input,
        FieldsInputWidget .field-border.field-valid MaskedInput,
        FieldsInputWidget .field-border.field-valid Switch,
        FieldsInputWidget .field-border.field-valid RadioSet {
            border: tall #2c5919;
        }
        FieldsInputWidget .field-border.field-invalid TextArea,
        FieldsInputWidget .field-border.field-invalid Input,
        FieldsInputWidget .field-border.field-invalid MaskedInput,
        FieldsInputWidget .field-border.field-invalid Switch,
        FieldsInputWidget .field-border.field-invalid RadioSet {
            border: tall #652c19;
        }

        /* --- action bar --- */
        FieldsInputWidget HorizontalGroup {
            height: auto;
            margin-top: 1;
        }
        #fields_cancel_btn {
            margin-right: 1;
        }
        """

    def __init__(self, fields: dict[str, TuiFieldInfo], loaders: WidgetSelector, title: str | None = None):
        super().__init__()
        self.fields = fields
        self.loaders = loaders
        # one-line header above the fields; empty or None renders no header
        self.form_title = title

    def _all_valid(self) -> bool:
        return all(field_info.is_valid for field_info in self.fields.values())

    def _refresh_done_button(self) -> None:
        self.query_one('#done_btn', Button).disabled = not self._all_valid()

    def compose(self) -> ComposeResult:
        if self.form_title:
            yield Static(self.form_title, classes='form-title')
        widgets = {name: create_display_widget(field_info, self.loaders) for name, field_info in self.fields.items()}
        yield from widgets.values()
        with HorizontalGroup():
            yield Button('Cancel', id='fields_cancel_btn')
            yield Button('Done', id='done_btn', disabled=not self._all_valid())

    def on_mount(self) -> None:
        # child widgets have now mounted and may have normalized their values
        # (e.g. MultiLangTextWidget replaces None with an empty MultiLangStr)
        self._refresh_done_button()

    @on(Button.Pressed, '#done_btn')
    def handle_done_btn(self, event: Button.Pressed) -> None:
        event.stop()
        self.post_message(DoneMessage())

    @on(Button.Pressed, '#fields_cancel_btn')
    def handle_cancel_btn(self, event: Button.Pressed) -> None:
        event.stop()
        self.post_message(CancelMessage())

    @on(FieldLoadDone)
    @on(FieldValueChanged)
    def handle_field_changed(self, event: FieldLoadDone | FieldValueChanged) -> None:
        # field-level messages are consumed here; stop them from bubbling on
        # to unrelated widgets above (e.g. an enclosing relationship display
        # widget would recompose and wipe a nested form)
        event.stop()
        self._refresh_done_button()
