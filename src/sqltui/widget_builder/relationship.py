from typing import TYPE_CHECKING

from sqlmodel import SQLModel
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Button, Label, ListItem, ListView

from sqltui.model import RelationshipType, TuiFieldInfo, get_class_fields
from sqltui.widget_builder.base_widget_builder import WidgetBuilder
from sqltui.widget_builder.fields import CancelMessage, DoneMessage, FieldsInputWidget

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector


class RelationshipInstanceRemoved(Message):
    def __init__(self, instance_index: int) -> None:
        super().__init__()
        self.instance_index = instance_index


class InstanceWidget(Horizontal):
    def __init__(self, index: int, text: str, **kwargs):
        super().__init__(**kwargs)
        self.index = index
        self.text = text

    def compose(self) -> ComposeResult:
        yield Label(self.text)
        yield Button('X', classes='remove_btn')

    @on(Button.Pressed, ".remove_btn")
    def handle_remove_btn(self, _event: Button.Pressed) -> None:
        self.post_message(RelationshipInstanceRemoved(self.index))


def _uneditable_reason(field_info: TuiFieldInfo) -> str | None:
    """Why ``field_info`` cannot be edited interactively, or ``None`` if it can.

    Constructing a related instance requires a concrete SQLModel class, and
    ``back_populates`` names the reverse field on that class, which is
    excluded from the sub-form so the two forms don't nest circularly.
    Relationships failing either check are shown read-only (with a
    notification) instead of crashing the app.
    """
    field_type = field_info.field_type
    if not (isinstance(field_type, type) and issubclass(field_type, SQLModel)):
        return f'Cannot edit relationship {field_info.full_name!r}: expected a SQLModel class'
    if field_info.back_populates is None:
        return f'Cannot edit relationship {field_info.full_name!r}: back_populates is required'
    return None


class RelationshipManyWidget(Vertical):
    DEFAULT_CSS = """
        RelationshipManyWidget {
            height: auto;
            border-left: solid $primary;
            padding-left: 2;
        }
        RelationshipManyWidget ListView {
            height: auto;
            /* Optional: cap height so it scrolls if the list gets long */
            /* max-height: 10; */
        }
        RelationshipManyWidget Horizontal {
            height: auto;
        }
        /* rows sit flush like a table: the non-compact remove button defines
           the row height, so entries need no padding or margin of their own */
        RelationshipManyWidget InstanceWidget {
            height: auto;
        }
        /* compose() pads the entry text to a common width, so the remove
           button sits right after it at one shared x; the label fills the
           row height so its text lands on the middle row */
        RelationshipManyWidget InstanceWidget Label {
            height: 3;
            content-align: left middle;
        }
        RelationshipManyWidget InstanceWidget Button.remove_btn {
            /* non-compact: fills the row height; min-width/padding shrink the
               button below the theme's min-width: 16 */
            min-width: 3;
            padding: 0 1;
            margin-left: 1;
        }
        /* tone the list cursor down to the form's border palette instead of
           the theme's full-width blue slab */
        RelationshipManyWidget ListView > ListItem.-highlight {
            background: #24344d;
        }
        RelationshipManyWidget ListView:focus > ListItem.-highlight {
            background: #35476b;
        }
        /* scoped: a bare type selector would leak into the root form's
           scrollable FieldsInputWidget via global DEFAULT_CSS */
        RelationshipManyWidget FieldsInputWidget {
            height: auto;
        }
        """

    def __init__(self, field_info: TuiFieldInfo, selector: WidgetSelector, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._edit_error = _uneditable_reason(field_info)
        self.instance_field_infos: dict[str, TuiFieldInfo] | None = None
        self.add_instance_widget: FieldsInputWidget | None = None
        self.selector = selector

    def on_mount(self) -> None:
        if self._edit_error is not None:
            self.notify(self._edit_error, severity='warning')

    def compose(self) -> ComposeResult:
        instances = list(self.field_info.current_value)
        # pad every entry to the longest text so the remove buttons below
        # line up at one shared x without a stretched label column
        pad = max((len(str(instance)) for instance in instances), default=0)
        instance_widgets = [ListItem(InstanceWidget(index=i, text=str(instance).ljust(pad))) for i, instance in enumerate(instances)]
        # the list itself has nothing to focus (entries are edited via the
        # add form, not inline), so keep tabbing from stopping on it
        instance_list = ListView(*instance_widgets)
        instance_list.can_focus = False
        yield instance_list
        if self.add_instance_widget is not None:
            yield self.add_instance_widget
        elif self._edit_error is None:
            yield Button('Add', classes='add_btn')

    @on(RelationshipInstanceRemoved)
    def handle_instance_removed(self, event: RelationshipInstanceRemoved) -> None:
        del self.field_info.current_value[event.instance_index]
        self.refresh(recompose=True)
        self.focus()

    def _focus_first_focusable(self, widget: Widget | None) -> None:
        if widget is None:
            return
        # prefer a descendant (the container itself is focusable, but e.g. a
        # VerticalScroll sub-form should land on its first input, not itself)
        for node in list(widget.walk_children(with_self=False)) + [widget]:
            if isinstance(node, Widget) and node.focusable:
                node.focus()
                return

    @on(Button.Pressed, ".add_btn")
    def handle_add_btn(self, _event: Button.Pressed) -> None:
        # only reachable when editable: uneditable relationships get no Add button
        self.instance_field_infos = get_class_fields(
            self.field_info.field_type,
            self.field_info.full_name,
            exclude={self.field_info.back_populates}
        )
        self.add_instance_widget = FieldsInputWidget(
            self.instance_field_infos, self.selector, title=f'New {self.field_info.field_type.__name__}'
        )
        self.refresh(recompose=True)
        # recompose is asynchronous; focus the new sub-form's first input once mounted
        self.call_after_refresh(self._focus_first_focusable, self.add_instance_widget)

    @on(DoneMessage)
    def handle_instance_values_filled(self, event: DoneMessage) -> None:
        event.stop()
        if self.instance_field_infos is not None:
            data = {name: field_info.current_value for name, field_info in self.instance_field_infos.items()}
            self.field_info.current_value.append(self.field_info.field_type(**data))
            self.instance_field_infos = None
            self.add_instance_widget = None
            self.refresh(recompose=True)
            # land on the Add button so adding another instance is one keypress away
            self.call_after_refresh(self._focus_add_btn)

    def _focus_add_btn(self) -> None:
        try:
            self.query_one(".add_btn", Button).focus()
        except NoMatches:
            pass

    @on(CancelMessage)
    def handle_instance_add_cancelled(self, event: CancelMessage) -> None:
        event.stop()
        self.instance_field_infos = None
        self.add_instance_widget = None
        self.refresh(recompose=True)


class RelationshipMany(WidgetBuilder):
    def name(self) -> str:
        return 'Edit'

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return field_info.relationship_type == RelationshipType.MANY

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return RelationshipManyWidget(field_info, selector)


class RelationshipSingleWidget(Vertical):
    DEFAULT_CSS = """
        RelationshipSingleWidget {
            height: auto;
            border-left: solid $primary;
            padding-left: 2;
        }
        RelationshipSingleWidget ListView {
            height: auto;
            /* Optional: cap height so it scrolls if the list gets long */
            /* max-height: 10; */
        }
        RelationshipSingleWidget Horizontal {
            height: auto;
        }
        /* scoped, see RelationshipManyWidget.DEFAULT_CSS */
        RelationshipSingleWidget FieldsInputWidget {
            height: auto;
            border-left: solid $primary;
            padding-left: 1;
        }
        """

    def __init__(self, field_info: TuiFieldInfo, selector: WidgetSelector, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self.selector = selector
        self._edit_error = _uneditable_reason(field_info)
        self.instance_field_infos: dict[str, TuiFieldInfo] | None = None
        self.add_instance_widget: FieldsInputWidget | None = None
        if self._edit_error is None:
            self._reset_instance_form()

    def _reset_instance_form(self) -> None:
        self.instance_field_infos = get_class_fields(
            self.field_info.field_type,
            self.field_info.full_name,
            exclude={self.field_info.back_populates}
        )
        self.add_instance_widget = FieldsInputWidget(
            self.instance_field_infos, self.selector, title=f'New {self.field_info.field_type.__name__}'
        )

    def on_mount(self) -> None:
        if self._edit_error is not None:
            self.notify(self._edit_error, severity='warning')

    def compose(self) -> ComposeResult:
        if self.add_instance_widget is not None:
            yield self.add_instance_widget
        else:
            # not editable: show the current value read-only
            current = self.field_info.current_value
            yield Label(f'{current} (read-only)' if current is not None else '(empty, read-only)')

    @on(DoneMessage)
    def handle_instance_values_filled(self, event: DoneMessage) -> None:
        event.stop()
        if self.instance_field_infos is None:
            return
        data = {name: field_info.current_value for name, field_info in self.instance_field_infos.items()}
        self.field_info.current_value = self.field_info.field_type(**data)

    @on(CancelMessage)
    def handle_instance_cancelled(self, event: CancelMessage) -> None:
        event.stop()
        self._reset_instance_form()
        self.refresh(recompose=True)


class RelationshipSingle(WidgetBuilder):
    def name(self) -> str:
        return 'Edit'

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return field_info.relationship_type == RelationshipType.SINGLE

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return RelationshipSingleWidget(field_info, selector)
