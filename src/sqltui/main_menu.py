import asyncio
import inspect
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, ClassVar, get_origin

from sqlmodel import Session, SQLModel, select
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.screen import Screen
from textual.widgets import Label, RadioSet

from .model import get_class_fields
from .tui import apply_field_values, build
from .widget_builder.fields import CancelMessage, DoneMessage, FieldsInputWidget
from .widget_builder.selector import WidgetSelector

# actions may be plain callables or coroutines; the menu awaits whatever the
# action returns, so UI-needing actions (e.g. create_new) can await the menu's
# embedded form/picker screens
type MenuInstanceAction[T: SQLModel] = (
        Callable[[T, Session], T | list[T] | None]
        | Callable[[T, Session], Awaitable[T | list[T] | None]]
)
type MenuClassAction[T: SQLModel] = (
        Callable[[type[T], Session], T | list[T] | None]
        | Callable[[type[T], Session], Awaitable[T | list[T] | None]]
)
type MenuAction[T: SQLModel] = MenuInstanceAction[T] | MenuClassAction[T]

def _is_class_action(action: Callable) -> bool:
    """Whether ``action`` takes a model class (rather than an instance) first.

    Class actions annotate their first parameter as ``type[T]`` (whose origin
    is ``type``); instance actions annotate it as the model type itself.
    """
    parameters = list(inspect.signature(action).parameters.values())
    if not parameters:
        return False
    annotation = parameters[0].annotation
    return annotation is not inspect.Parameter.empty and get_origin(annotation) is type


def _action_name(action: Callable) -> str:
    """Display name for an action: its ``__name__`` with underscores as spaces."""
    return getattr(action, '__name__', str(action)).replace('_', ' ')


class MenuClass[T: SQLModel]:
    def __init__(
            self,
            model_class: type[T],
            widget_selector: WidgetSelector | None = None,
            actions: list[MenuAction] | None = None
    ):
        self.model_class = model_class
        self.widget_selector = widget_selector or WidgetSelector.default()
        actions = actions if actions is not None else create_default_actions()
        self.class_actions: list[MenuClassAction] = [a for a in actions if _is_class_action(a)]
        self.instance_actions: list[MenuInstanceAction] = [a for a in actions if not _is_class_action(a)]


def create_default_actions() -> list[MenuAction]:
    return [save_to_db, create_new, load_from_db]


def create_new[T: SQLModel](model_class: type[T], _session: Session) -> T | None:
    """Interactively create a new instance of ``model_class``.
    """
    return build(model_class)


def save_to_db[T: SQLModel](model: T, session: Session) -> T:
    """Add ``model`` to the session and commit it."""
    session.add(model)
    session.commit()
    return model


def load_from_db[T: SQLModel](model_class: type[T], session: Session) -> T | None:
    """Pick an existing instance of ``model_class`` from the database and edit it.

    Returns the edited instance, or ``None`` if the user cancelled, nothing is
    stored for the model, or no menu is running to pick from.
    """
    instances = list(session.exec(select(model_class)).all())
    instance = None  # TODO: create small app to choose from instances
    return instance




def main_menu(session: Session, menu_classes: Sequence[MenuClass] | None = None) -> None:
    """Open the interactive main menu (blocks until the user quits).

    If ``menu_options`` is ``None``, one option per mapped SQLModel class is
    created. Choosing a model class opens its class actions; an action that
    returns an instance (or a list of them) opens an instance action menu that
    runs the chosen action for that instance (or all of them); an action that
    returns nothing goes back to the main menu.
    """
    if menu_classes is None:
        menu_classes = [MenuClass(mapper.class_) for mapper in SQLModel._sa_registry.mappers]
    # TODO
