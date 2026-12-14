from typing import TYPE_CHECKING, ClassVar

from sqlalchemy import inspect as sqlalchemy_inspect
from sqlalchemy.exc import NoInspectionAvailable
from sqlmodel import Session, SQLModel, select
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.widget import Widget
from textual.widgets import Button, Label, ListItem, ListView, SelectionList

# Selection is re-exported from textual.widgets.selection_list, but not from
# textual.widgets itself
from textual.widgets.selection_list import Selection

from sqltui.model import RelationshipType, TuiFieldInfo, describe_instance
from sqltui.widget_builder.base_widget_builder import (
    FieldLoadDone,
    WidgetBuilder,
    split_types,
)

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector


def _instance_key(instance: SQLModel) -> tuple | int:
    """Identifies a row across objects: its primary key values when it has a
    persisted primary key (the same session hands out the same objects, but a
    query elsewhere may return fresh ones), Python identity otherwise (unsaved
    instances have no key yet)."""
    try:
        pk_columns = sqlalchemy_inspect(type(instance)).primary_key
    except NoInspectionAvailable:
        pk_columns = ()
    pk = tuple(getattr(instance, column.key) for column in pk_columns)
    if not pk or any(value is None for value in pk):
        return id(instance)
    return pk


def _membership_keys(instances) -> set:
    return {_instance_key(instance) for instance in instances}


class _PickBase(Vertical):
    """Picker plumbing shared by the single and many pickers: the queried
    instances, the empty-table behaviour (warning notification, close with the
    field's value unchanged) and the Escape binding."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('escape', 'cancel', 'Cancel'),
    ]

    def __init__(self, field_info: TuiFieldInfo, session: Session, model: type[SQLModel], **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._model = model
        self._instances = list(session.exec(select(model)).all())

    def on_mount(self) -> None:
        if not self._instances:
            self.notify(f'No {self._model.__name__} instances found', severity='warning')
            self.post_message(FieldLoadDone(self.field_info))
            return
        self._focus_list()

    def _heading(self) -> str:
        """One line above the pick list: what is being picked, how many are
        stored, and what the field holds so far."""
        raise NotImplementedError

    def _focus_list(self) -> None:
        raise NotImplementedError

    def action_cancel(self) -> None:
        self.post_message(FieldLoadDone(self.field_info))


class PickFromDbWidget(_PickBase):
    """Pick list over the stored instances of a model.

    Choosing an entry assigns it to the field and closes the picker;
    cancelling closes it with the field's value unchanged.
    """

    DEFAULT_CSS = """
        PickFromDbWidget {
            height: auto;
            border-left: solid $primary;
            padding-left: 2;
        }
        /* one line, so a long current value can't push the pick list down */
        PickFromDbWidget Label.pick-title {
            text-style: bold;
            text-wrap: nowrap;
            text-overflow: ellipsis;
            margin-bottom: 1;
        }
        PickFromDbWidget ListView {
            height: auto;
            max-height: 12;
        }
        """

    def _heading(self) -> str:
        current = self.field_info.current_value
        held = f'currently "{describe_instance(current)}"' if current is not None else 'no value yet'
        return f'Pick {self._model.__name__} ({len(self._instances)} stored) — {held}'

    def compose(self) -> ComposeResult:
        yield Label(self._heading(), classes='pick-title')
        yield ListView(*[ListItem(Label(str(instance))) for instance in self._instances])
        yield Button('Cancel', id='cancel_btn')

    def _focus_list(self) -> None:
        self.query_one(ListView).focus()

    @on(ListView.Selected)
    def handle_selected(self, event: ListView.Selected) -> None:
        self.field_info.current_value = self._instances[event.index]
        self.post_message(FieldLoadDone(self.field_info))

    @on(Button.Pressed, '#cancel_btn')
    def handle_cancel(self, _event: Button.Pressed) -> None:
        self.action_cancel()


class PickManyFromDbWidget(_PickBase):
    """Multi-select picker over the stored instances of a model.

    Add appends the newly picked instances to the field's list; instances the
    field already holds show up pre-checked and disabled, so confirming can
    only add new ones. Cancelling closes the picker with the value unchanged.
    """

    DEFAULT_CSS = """
        PickManyFromDbWidget {
            height: auto;
            border-left: solid $primary;
            padding-left: 2;
        }
        /* scoped: a bare type selector would leak into other pickers and
           forms via global DEFAULT_CSS */
        PickManyFromDbWidget SelectionList {
            height: auto;
            max-height: 12;
        }
        /* one line, see PickFromDbWidget.DEFAULT_CSS */
        PickManyFromDbWidget Label.pick-title {
            text-style: bold;
            text-wrap: nowrap;
            text-overflow: ellipsis;
            margin-bottom: 1;
        }
        """

    def __init__(self, field_info: TuiFieldInfo, session: Session, model: type[SQLModel], **kwargs):
        super().__init__(field_info, session, model, **kwargs)
        self._member_keys = _membership_keys(field_info.current_value)
        # SelectionList tracks values in dicts, so SQLModel instances (which
        # are unhashable) can't be values themselves: select the instance
        # keys and map them back on confirm
        self._by_key = {_instance_key(instance): instance for instance in self._instances}

    def _heading(self) -> str:
        heading = f'Add {self._model.__name__} ({len(self._instances)} stored)'
        if self._member_keys:
            heading += f' — {len(self._member_keys)} already selected'
        return heading

    def compose(self) -> ComposeResult:
        yield Label(self._heading(), classes='pick-title')
        yield SelectionList(
            *[
                Selection(
                    str(instance),
                    _instance_key(instance),
                    initial_state=_instance_key(instance) in self._member_keys,
                    disabled=_instance_key(instance) in self._member_keys,
                )
                for instance in self._instances
            ]
        )
        with Horizontal():
            yield Button('Add', id='add_btn')
            yield Button('Cancel', id='cancel_btn')

    def _focus_list(self) -> None:
        self.query_one(SelectionList).focus()

    @on(Button.Pressed, '#add_btn')
    def handle_add(self, _event: Button.Pressed) -> None:
        # pre-checked members are in .selected too, so filter them out:
        # confirming only ever appends instances the field doesn't hold yet
        member_keys = self._member_keys
        self.field_info.current_value.extend(
            self._by_key[key]
            for key in self.query_one(SelectionList).selected
            if key not in member_keys
        )
        self.post_message(FieldLoadDone(self.field_info))

    @on(Button.Pressed, '#cancel_btn')
    def handle_cancel(self, _event: Button.Pressed) -> None:
        self.action_cancel()


class PickFromDb(WidgetBuilder):
    """Field loader that picks stored instances of ``model`` from the database.

    Register with ``selector.with_loader(PickFromDb(session, Model))``. It
    loads on relationship fields of ``Model`` (``Model | None`` unions
    included): SINGLE fields pick one instance, MANY fields multi-select and
    append the picked instances to the field's list (instances the field
    already holds show up pre-checked and locked). Narrow it further with
    ``for_field()``. When the table is empty the picker notifies a warning and
    closes, leaving the field's value unchanged.
    """

    def __init__(self, session: Session, model: type[SQLModel]):
        self.session = session
        self.model = model

    def name(self) -> str:
        return f'Pick {self.model.__name__}'

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        if field_info.relationship_type not in (RelationshipType.SINGLE, RelationshipType.MANY):
            return False
        return self.model in split_types(field_info.field_type)

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        if field_info.relationship_type == RelationshipType.MANY:
            return PickManyFromDbWidget(field_info, self.session, self.model)
        return PickFromDbWidget(field_info, self.session, self.model)
