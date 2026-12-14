"""Interactive main menu over SQLModel classes and their actions.

:func:`main_menu` drives a loop of small Textual apps: first a model choice,
then the class actions of the chosen model, then the instance actions of
whatever an action returned (an instance or a list of instances). Every menu
is a freshly created :class:`ChoiceApp`, every choice is a radio button with
vim-style j/k bindings, and every menu offers a Cancel option.

The default actions open their forms with the model option's widget selector,
augmented with an automatic :class:`~sqltui.widget_builder.db.PickFromDb`
loader for every mapped SQLModel class, so relationship fields can pick
stored instances without manual registration.
"""

import inspect
from collections.abc import Callable, Sequence
from typing import ClassVar, get_origin

from sqlmodel import Session, SQLModel, select
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.widgets import RadioButton, RadioSet, Static

from .model import describe_instance
from .tui import build
from .widget_builder.db import PickFromDb
from .widget_builder.selector import WidgetSelector

# actions are always plain callables no coroutines
type MenuInstanceAction[T: SQLModel] = Callable[[T, Session], T | list[T] | None]
type MenuClassAction[T: SQLModel] = Callable[[type[T], Session], T | list[T] | None]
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


class ModelOption[T: SQLModel]:
    def __init__(
            self,
            model_class: type[T],
            widget_selector: WidgetSelector | None = None,
            actions: list[MenuAction] | None = None
    ):
        self.model_class = model_class
        self.widget_selector = widget_selector or WidgetSelector.default()
        actions = actions if actions is not None else self._default_actions()
        self.class_actions: list[MenuClassAction] = [a for a in actions if _is_class_action(a)]
        self.instance_actions: list[MenuInstanceAction] = [a for a in actions if not _is_class_action(a)]

    def _default_actions(self) -> list[MenuAction]:
        """The default actions, bound to this option.

        ``edit``/``create_new`` open their form with the option's widget
        selector (read at call time, so replacing it later takes effect),
        augmented with the automatic PickFromDb loaders for the session they
        are called with. Whatever the form returns is committed to the session,
        so an explicit save action is not needed.
        """
        def edit(model: SQLModel, session: Session) -> SQLModel | None:
            """Interactively edit ``model`` and store it; returns it (or ``None`` on cancel)."""
            result = build(model, _selector_with_auto_pickers(self.widget_selector, session))
            return _save(result, session) if result is not None else None

        def create_new(model_class: type[SQLModel], session: Session) -> SQLModel | None:
            """Interactively create a new instance of ``model_class`` and store it."""
            result = build(model_class, _selector_with_auto_pickers(self.widget_selector, session))
            return _save(result, session) if result is not None else None

        return [edit, delete, create_new, load_from_db]


def _selector_with_auto_pickers(selector: WidgetSelector, session: Session) -> WidgetSelector:
    """``selector`` plus a PickFromDb loader for every mapped SQLModel class
    that doesn't have one yet.

    The menu's form-opening actions use this, so every relationship field in
    every form (nested sub-forms share the selector) can pick stored instances
    of its related model without manual registration. Manually registered
    PickFromDb loaders keep priority and aren't duplicated.
    """
    # noinspection protected-member
    covered = {loader.model for loader in selector.field_loader if isinstance(loader, PickFromDb)}
    loaders = list(selector.field_loader)
    # noinspection protected-member
    for mapper in SQLModel._sa_registry.mappers:
        if mapper.class_ not in covered:
            loaders.append(PickFromDb(session, mapper.class_))
    return WidgetSelector(list(selector.displayer), loaders)


def delete[T: SQLModel](model: T, session: Session) -> None:
    """Remove ``model`` from the database; returns ``None`` (back to the model menu)."""
    session.delete(model)
    session.commit()


def _save[T: SQLModel](model: T, session: Session) -> T:
    """Add ``model`` to the session and commit it (the auto-save behind ``edit``
    and ``create_new``)."""
    session.add(model)
    session.commit()
    return model


def load_from_db[T: SQLModel](model_class: type[T], session: Session) -> T | None:
    """Pick an existing instance of ``model_class`` from the database.

    Opens a fresh choice menu listing all stored instances (via ``str()``) and
    returns the chosen one. Returns ``None`` if the user cancelled or nothing
    is stored for the model.
    """
    instances = list(session.exec(select(model_class)).all())
    if not instances:
        return None
    options = [(str(instance), instance) for instance in instances]
    return _run_choice_app(f'Choose a {model_class.__name__}', options)


class MenuRadioSet(RadioSet):
    """A :class:`RadioSet` with vim-style ``j``/``k`` bindings on top of the
    arrow keys and ``enter``/``space`` to press the highlighted button."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('j', 'next_button', show=False),
        Binding('k', 'previous_button', show=False),
    ]


class ChoiceApp(App[object]):
    """Single-choice menu: one radio button per option plus a Cancel button.

    ``options`` is a sequence of ``(label, value)`` pairs. Once the app has
    exited, :attr:`result` holds the value of the chosen option, or ``None``
    if the user cancelled.
    """

    DEFAULT_CSS = """
    ChoiceApp #title {
        text-style: bold;
        margin-bottom: 1;
    }
    """

    def __init__(self, title: str, options: Sequence[tuple[str, object]]):
        super().__init__()
        self.title = title
        self._options = list(options)
        self.result: object | None = None

    def compose(self) -> ComposeResult:
        yield Static(self.title, id='title')
        with MenuRadioSet(id='choices'):
            for index, (label, _value) in enumerate(self._options):
                yield RadioButton(label, id=f'option_{index}')
            yield RadioButton('Cancel', id='cancel')

    def on_mount(self) -> None:
        self.query_one(MenuRadioSet).focus()

    @on(RadioSet.Changed)
    def _handle_choice(self, event: RadioSet.Changed) -> None:
        if event.pressed.id == 'cancel':
            self.result = None
        else:
            index = int(event.pressed.id.removeprefix('option_'))
            self.result = self._options[index][1]
        self.exit()


def _run_choice_app(title: str, options: Sequence[tuple[str, object]]) -> object | None:
    """Open a fresh :class:`ChoiceApp` and return the chosen value, or ``None`` on cancel."""
    app = ChoiceApp(title, options)
    app.run()
    return app.result


def _choose_model_option(model_options: Sequence[ModelOption]) -> ModelOption | None:
    """Let the user pick one of ``model_options``; ``None`` means cancel."""
    options = [(option.model_class.__name__, option) for option in model_options]
    return _run_choice_app('Choose a model', options)


def _choose_action(title: str, actions: Sequence[Callable]) -> Callable | None:
    """Let the user pick one of ``actions``; ``None`` means cancel (or no actions)."""
    if not actions:
        return None
    return _run_choice_app(title, [(_action_name(action), action) for action in actions])


def _normalize_result(result: SQLModel | list[SQLModel] | None) -> SQLModel | list[SQLModel] | None:
    """Treat ``None`` and empty lists as "nothing to act on"."""
    if result is None or (isinstance(result, list) and not result):
        return None
    return result


def main_menu(session: Session, model_options: Sequence[ModelOption] | None = None) -> None:
    """Open the interactive main menu (blocks until the user quits).

    If ``model_options`` is ``None``, one option per mapped SQLModel class is
    created. Choosing a model class opens its class actions; an action that
    returns an instance (or a list of them) opens an instance action menu that
    runs the chosen action for that instance (or all of them); an action that
    returns nothing goes back to the main menu.

    The default actions' forms carry an automatic PickFromDb loader for every
    mapped SQLModel class (see :func:`_selector_with_auto_pickers`), so
    relationship fields offer a "Pick X" button for stored instances without
    manual registration.
    """
    if model_options is None:
        # noinspection protected-member
        model_options = [ModelOption(mapper.class_) for mapper in SQLModel._sa_registry.mappers]

    # The current object to act on: no model class chosen (None), a single
    # instance, or a list of instances of one model class.
    target: SQLModel | list[SQLModel] | None = None
    model_option: ModelOption | None = None

    while True:
        if target is None:
            model_option = _choose_model_option(model_options)
            if model_option is None:
                # cancelled at the main menu: quit
                return
            action = _choose_action(f'{model_option.model_class.__name__} class actions', model_option.class_actions)
            if action is None:
                # cancelled: choose a model class again
                continue
            target = _normalize_result(action(model_option.model_class, session))
            if target is None:
                continue

        assert model_option is not None
        action = _choose_action(
            f'{model_option.model_class.__name__} actions'
            + (f' ({len(target)} instances)' if isinstance(target, list) else f': {describe_instance(target)}'),
            model_option.instance_actions,
        )
        if action is None:
            # cancelled: choose a model class again
            target = None
            continue

        if isinstance(target, list):
            # run the action on every instance and collect what came back
            results: list[SQLModel] = []
            for instance in target:
                result = action(instance, session)
                if result is None:
                    continue
                if isinstance(result, list):
                    results.extend(result)
                else:
                    results.append(result)
            target = _normalize_result(results)
        else:
            target = _normalize_result(action(target, session))
