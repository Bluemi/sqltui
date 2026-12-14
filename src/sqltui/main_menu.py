"""Interactive main menu over SQLModel classes and their actions.

:func:`main_menu` drives a loop of small Textual apps: first a model choice,
then the class actions of the chosen model, then the instance actions of
whatever an action returned (an instance or a list of instances). Every menu
is a freshly created :class:`ChoiceApp`, every choice is a radio button with
vim-style j/k bindings, and every menu offers a Cancel option.

Every menu says what it acts on and what the step before it did: model menus
count the stored instances of their class, instance menus name their target (or
list the instances of a list target), and a one-line note reports what just
happened — what was saved, what was deleted, that a table was empty.

The default actions open their forms with the model option's widget selector,
augmented with an automatic :class:`~sqltui.widget_builder.db.PickFromDb`
loader for every mapped SQLModel class, so relationship fields can pick
stored instances without manual registration.
"""

import inspect
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import ClassVar, get_origin

from sqlalchemy import func
from sqlalchemy import inspect as sqlalchemy_inspect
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


def _plural(name: str) -> str:
    """Naive plural of a model class name for menu lines: ``Event`` → ``Events``."""
    return f'{name}s'


class MenuStatus:
    """What the step that just ran did, as the note line of the next menu.

    An action that wants to report declares a third parameter and calls
    :meth:`note` on it (see :func:`_call_action`); :func:`main_menu` shows the
    message above the menu that follows the step and then forgets it.
    """

    def __init__(self) -> None:
        self.message: str | None = None

    def note(self, message: str) -> None:
        """Record ``message`` as what just happened."""
        self.message = message

    def reset(self) -> None:
        """Forget the note; called before every step."""
        self.message = None


@dataclass(frozen=True)
class Confirmation:
    """How :func:`main_menu` asks about a destructive action and reports it.

    Carried by an action as ``action.confirm`` — :func:`delete` uses
    ``Confirmation('Delete', 'Deleted')``. ``ask`` heads the confirmation menu
    (``Delete "Alice"?``, ``Delete 3 Events?``), ``done`` starts the note that
    follows the step.
    """

    ask: str
    done: str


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
        so an explicit save action is not needed; both also report the outcome
        as the note of the next menu.
        """
        def edit(model: SQLModel, session: Session, status: MenuStatus | None = None) -> SQLModel | None:
            """Interactively edit ``model`` and store it; returns it (or ``None`` on cancel)."""
            pickers = _selector_with_auto_pickers(self.widget_selector, session)
            return _edit_and_store(model, session, pickers, status)

        def create_new(
                model_class: type[SQLModel],
                session: Session,
                status: MenuStatus | None = None,
        ) -> SQLModel | None:
            """Interactively create a new instance of ``model_class`` and store it."""
            pickers = _selector_with_auto_pickers(self.widget_selector, session)
            return _edit_and_store(model_class, session, pickers, status)

        return [edit, delete, create_new, load_from_db]


def _edit_and_store[T: SQLModel](
        cls_or_instance: type[T] | T,
        session: Session,
        selector: WidgetSelector,
        status: MenuStatus | None,
) -> T | None:
    """Fill in the form for ``cls_or_instance``, store what it returns, and
    report the outcome: a finished form says what was saved, a cancelled one
    that nothing was stored."""
    result = build(cls_or_instance, selector)
    if result is None:
        _report(status, 'Cancelled — nothing stored')
        return None
    _save(result, session)
    _report(status, f'Saved "{describe_instance(result)}"')
    return result


def _report(status: MenuStatus | None, message: str) -> None:
    """Record ``message`` when the action was called with something to report into."""
    if status is not None:
        status.note(message)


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
    """Remove ``model`` from the database; returns ``None`` (back to the model menu).

    :func:`main_menu` asks before running it — naming the instance for a single
    target, once for a whole list of them — because of its ``confirm``
    :class:`Confirmation`.
    """
    session.delete(model)
    session.commit()


delete.confirm = Confirmation('Delete', 'Deleted')


def _save[T: SQLModel](model: T, session: Session) -> T:
    """Add ``model`` to the session and commit it (the auto-save behind ``edit``
    and ``create_new``)."""
    session.add(model)
    session.commit()
    return model


def load_from_db[T: SQLModel](model_class: type[T], session: Session, status: MenuStatus | None = None) -> T | None:
    """Pick an existing instance of ``model_class`` from the database.

    Opens a fresh choice menu listing all stored instances (via ``str()``, with
    their number in the title) and returns the chosen one. Returns ``None`` if
    the user cancelled or nothing is stored for the model; an empty table is
    reported as the note of the next menu, so the jump back isn't silent.
    """
    instances = list(session.exec(select(model_class)).all())
    if not instances:
        _report(status, f'No {model_class.__name__} stored yet')
        return None
    options = [(str(instance), instance) for instance in instances]
    return _run_choice_app(f'Choose a {model_class.__name__} ({len(instances)} stored)', options)


class MenuRadioSet(RadioSet):
    """A :class:`RadioSet` with vim-style ``j``/``k`` bindings on top of the
    arrow keys and ``enter``/``space`` to press the highlighted button."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('j', 'next_button', show=False),
        Binding('k', 'previous_button', show=False),
    ]


class ChoiceApp(App[object]):
    """Single-choice menu: one radio button per option plus a Cancel button.

    ``options`` is a sequence of ``(label, value)`` pairs. The optional
    ``context`` adds a muted line under the title describing what the menu acts
    on (which instances, how many are stored), the optional ``note`` an italic
    one reporting what the step before did. Once the app has exited,
    :attr:`result` holds the value of the chosen option, or ``None`` if the
    user cancelled.
    """

    DEFAULT_CSS = """
    ChoiceApp #title {
        text-style: bold;
    }
    /* one line each, never wrapped: a long instance list must not push the
       options off the screen */
    ChoiceApp .context {
        color: $text-muted;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    ChoiceApp .note {
        text-style: italic;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    /* the gap under the title block: with neither context nor note this is the
       single blank line the menus always had */
    ChoiceApp #choices {
        margin-top: 1;
    }
    """

    def __init__(
            self,
            title: str,
            options: Sequence[tuple[str, object]],
            context: str | None = None,
            note: str | None = None,
    ):
        super().__init__()
        self.title = title
        self._options = list(options)
        self.context = context
        self.note = note
        self.result: object | None = None

    def compose(self) -> ComposeResult:
        yield Static(self.title, id='title')
        if self.context:
            yield Static(self.context, classes='context')
        if self.note:
            yield Static(self.note, classes='note')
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


def _run_choice_app(
        title: str,
        options: Sequence[tuple[str, object]],
        context: str | None = None,
        note: str | None = None,
) -> object | None:
    """Open a fresh :class:`ChoiceApp` and return the chosen value, or ``None`` on cancel."""
    app = ChoiceApp(title, options, context, note)
    app.run()
    return app.result


def _stored_count(model_class: type[SQLModel], session: Session) -> int:
    """How many rows ``model_class`` has; ``0`` when it isn't mapped to a table."""
    if sqlalchemy_inspect(model_class, raiseerr=False) is None:
        return 0
    return session.exec(select(func.count()).select_from(model_class)).one()


def _instance_line(instances: Sequence[SQLModel], shown: int = 5, width: int = 24) -> str:
    """One line naming the instances of a list target: the first ``shown`` of
    them, short enough to stay on one line, ending in ``+N more``."""
    named = [describe_instance(instance, width) for instance in instances[:shown]]
    rest = len(instances) - len(named)
    line = ', '.join(named)
    return line if rest == 0 else f'{line}, +{rest} more'


def _choose_model_option(
        model_options: Sequence[ModelOption],
        session: Session,
        note: str | None = None,
) -> ModelOption | None:
    """Let the user pick one of ``model_options``; ``None`` means cancel.

    Every entry is labelled with how many instances of its model are stored, so
    empty tables are visible before choosing into them.
    """
    options = [
        (f'{option.model_class.__name__} ({_stored_count(option.model_class, session)} stored)', option)
        for option in model_options
    ]
    return _run_choice_app('Choose a model', options, note=note)


def _choose_action(
        title: str,
        actions: Sequence[Callable],
        context: str | None = None,
        note: str | None = None,
) -> Callable | None:
    """Let the user pick one of ``actions``; ``None`` means cancel (or no actions)."""
    if not actions:
        return None
    return _run_choice_app(
        title,
        [(_action_name(action), action) for action in actions],
        context=context,
        note=note,
    )


def _call_action(
        action: MenuAction,
        target: type[SQLModel] | SQLModel,
        session: Session,
        status: MenuStatus,
) -> SQLModel | list[SQLModel] | None:
    """Run ``action`` on ``target``, handing it ``status`` when it declares a third parameter."""
    if _reports_status(action):
        return action(target, session, status)  # type: ignore[call-arg]
    return action(target, session)


def _reports_status(action: Callable) -> bool:
    """Whether ``action`` takes a third parameter to report a note into."""
    try:
        return len(inspect.signature(action).parameters) >= 3
    except (TypeError, ValueError):
        # nothing to introspect (a C-level callable): it cannot report
        return False


def _confirm(action: Callable, target: SQLModel | list[SQLModel], model_class: type[SQLModel]) -> bool:
    """Ask before a destructive action runs: naming the instance for a single
    target, once for a whole list of them."""
    confirmation: Confirmation = action.confirm
    if isinstance(target, list):
        return _run_choice_app(
            f'{confirmation.ask} these {len(target)} {_plural(model_class.__name__)}?',
            [(confirmation.ask, True)],
            context=_instance_line(target),
        ) is True
    return _run_choice_app(f'{confirmation.ask} "{describe_instance(target)}"?', [(confirmation.ask, True)]) is True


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

    Every menu carries the context for its step: model menu entries count the
    stored instances of their class, the class-action menu counts them again,
    and the instance-action menu names the instance it acts on — or lists the
    first few of them for a list target. The menu after a step shows a note
    line with what happened: what was saved, what was deleted, that a table was
    empty, or that nothing was stored because a form was cancelled.

    Actions can report their own note by declaring a third parameter (a
    :class:`MenuStatus`, see :func:`_call_action`), and destructive ones ask
    first when they carry a ``confirm`` :class:`Confirmation` (as
    :func:`delete` does; a declined confirmation leaves the target untouched
    and the menu where it was).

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
    status = MenuStatus()
    # the note line for the next menu, set by the step that just ran
    note: str | None = None

    while True:
        if target is None:
            model_option = _choose_model_option(model_options, session, note)
            note = None
            if model_option is None:
                # cancelled at the main menu: quit
                return
            model_class = model_option.model_class
            action = _choose_action(
                f'{model_class.__name__} class actions ({_stored_count(model_class, session)} stored)',
                model_option.class_actions,
            )
            if action is None:
                # cancelled: choose a model class again
                continue
            status.reset()
            target = _normalize_result(_call_action(action, model_class, session, status))
            note = status.message
            if target is None:
                continue

        assert model_option is not None
        model_class = model_option.model_class
        action = _choose_action(
            f'{model_class.__name__} actions'
            + (f' ({len(target)} instances)' if isinstance(target, list) else f': {describe_instance(target)}'),
            model_option.instance_actions,
            context=_instance_line(target) if isinstance(target, list) else None,
            note=note,
        )
        note = None
        if action is None:
            # cancelled: choose a model class again
            target = None
            continue

        # the note of a destructive action is built before it runs: a deleted
        # instance cannot describe itself any more
        confirmation: Confirmation | None = getattr(action, 'confirm', None)
        done_note = None
        if confirmation is not None:
            done_note = (
                f'{confirmation.done} {len(target)} {_plural(model_class.__name__)}' if isinstance(target, list)
                else f'{confirmation.done} "{describe_instance(target)}"'
            )
            if not _confirm(action, target, model_class):
                # declined: the target stays as it is, the menu comes back
                note = f'{confirmation.ask} cancelled'
                continue

        status.reset()
        if isinstance(target, list):
            # run the action on every instance and collect what came back
            results: list[SQLModel] = []
            for instance in target:
                result = _call_action(action, instance, session, status)
                if result is None:
                    continue
                if isinstance(result, list):
                    results.extend(result)
                else:
                    results.append(result)
            target = _normalize_result(results)
        else:
            target = _normalize_result(_call_action(action, target, session, status))
        note = status.message or done_note
