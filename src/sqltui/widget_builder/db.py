from typing import TYPE_CHECKING, ClassVar

from sqlmodel import Session, SQLModel, select
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Vertical
from textual.widget import Widget
from textual.widgets import Button, Label, ListItem, ListView

from sqltui.model import RelationshipType, TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import (
    FieldLoadDone,
    WidgetBuilder,
    split_types,
)

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector


class PickFromDbWidget(Vertical):
    """Pick list over the stored instances of a model.

    Choosing an entry assigns it to the field and closes the picker;
    cancelling (or an empty table) closes it with the field's value unchanged.
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('escape', 'cancel', 'Cancel'),
    ]

    DEFAULT_CSS = """
        PickFromDbWidget {
            height: auto;
            border-left: solid $primary;
            padding-left: 2;
        }
        PickFromDbWidget ListView {
            height: auto;
            max-height: 12;
        }
        """

    def __init__(self, field_info: TuiFieldInfo, session: Session, model: type[SQLModel], **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._model = model
        self._instances = list(session.exec(select(model)).all())

    def compose(self) -> ComposeResult:
        yield ListView(*[ListItem(Label(str(instance))) for instance in self._instances])
        yield Button('Cancel', id='cancel_btn')

    def on_mount(self) -> None:
        if not self._instances:
            self.notify(f'No {self._model.__name__} instances found', severity='warning')
            self.post_message(FieldLoadDone(self.field_info))
            return
        self.query_one(ListView).focus()

    @on(ListView.Selected)
    def handle_selected(self, event: ListView.Selected) -> None:
        self.field_info.current_value = self._instances[event.index]
        self.post_message(FieldLoadDone(self.field_info))

    def action_cancel(self) -> None:
        self.post_message(FieldLoadDone(self.field_info))

    @on(Button.Pressed, '#cancel_btn')
    def handle_cancel(self, _event: Button.Pressed) -> None:
        self.action_cancel()


class PickFromDb(WidgetBuilder):
    """Field loader that picks a stored instance of ``model`` from the database.

    Register with ``selector.with_loader(PickFromDb(session, Model))``. It loads
    on SINGLE relationship fields whose type is ``Model`` (``Model | None``
    unions included); narrow it further with ``for_field()``. When the table is
    empty the picker notifies a warning and closes, leaving the field's value
    unchanged.
    """

    def __init__(self, session: Session, model: type[SQLModel]):
        self.session = session
        self.model = model

    def name(self) -> str:
        return f'Pick {self.model.__name__}'

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        if field_info.relationship_type != RelationshipType.SINGLE:
            return False
        return self.model in split_types(field_info.field_type)

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return PickFromDbWidget(field_info, self.session, self.model)
