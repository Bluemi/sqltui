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

# every menu gets this trailing option; selecting it goes back one step
_CANCEL_LABEL = 'cancel'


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


@dataclass
class _MenuStep:
    """One rendered menu: a title plus radio options with select callbacks."""
    title: str
    labels: list[str]
    payloads: list[Any]
    on_select: Callable[[Any], Any]


class _VimRadioSet(RadioSet):
    """RadioSet with vim-style j/k navigation on top of the arrow keys."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('j', 'next_button', 'Next option', show=False),
        Binding('k', 'previous_button', 'Previous option', show=False),
        *RadioSet.BINDINGS,
    ]


class MenuOption[T: SQLModel]:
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


async def create_new[T: SQLModel](model_class: type[T], session: Session) -> T | None:
    """Interactively create a new instance of ``model_class``.

    While the main menu is running, the instance is edited in the menu's
    embedded form; standalone, :func:`sqltui.build` opens its own form.
    Returns ``None`` if the user cancelled.
    """
    app = _current_app
    if app is not None:
        return await app.edit(model_class)
    return build(model_class)


def save_to_db[T: SQLModel](model: T, session: Session) -> None:
    """Add ``model`` to the session and commit it."""
    session.add(model)
    session.commit()
    app = _current_app
    if app is not None:
        app.notify(f'{type(model).__name__} saved to the database', severity='information')


async def load_from_db[T: SQLModel](model_class: type[T], session: Session) -> T | None:
    """Pick an existing instance of ``model_class`` from the database and edit it.

    Returns the edited instance, or ``None`` if the user cancelled, nothing is
    stored for the model, or no menu is running to pick from.
    """
    app = _current_app
    if app is None:
        return None
    instances = list(session.exec(select(model_class)).all())
    if not instances:
        app.notify(f'No {model_class.__name__} found', severity='warning')
        return None
    instance = await app.choose(
        f'{model_class.__name__}: load from db',
        [str(instance) for instance in instances],
        instances,
    )
    if instance is None:
        return None
    return await app.edit(instance)


class _ChoiceScreen(Screen):
    """Modal radio menu; dismisses with the chosen payload (or ``None``)."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('q', 'cancel', 'Cancel', show=False),
        Binding('escape', 'cancel', 'Cancel', show=False),
    ]

    def __init__(self, title: str, labels: list[str], payloads: list[Any]):
        super().__init__()
        self.title_text = title
        self._labels = labels
        self._payloads = payloads

    def compose(self) -> ComposeResult:
        yield Label(self.title_text, id='choice_title')
        yield _VimRadioSet(*self._labels, _CANCEL_LABEL, id='menu_choices')

    def on_mount(self) -> None:
        self.query_one('#menu_choices').focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    @on(RadioSet.Changed, '#menu_choices')
    def handle_changed(self, event: RadioSet.Changed) -> None:
        if event.index == len(self._labels):
            # trailing 'cancel' option: go back one step without choosing
            self.dismiss(None)
            return
        self.dismiss(self._payloads[event.index])


class FormScreen(Screen):
    """An sqltui form as a modal screen; dismisses with the edited instance."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('q', 'cancel', 'Cancel', show=False),
        Binding('escape', 'cancel', 'Cancel', show=False),
    ]

    def __init__(self, cls_or_instance: type[SQLModel] | SQLModel, selector: WidgetSelector):
        super().__init__()
        self.cls_or_instance = cls_or_instance
        self.selector = selector
        self.field_infos = get_class_fields(cls_or_instance, '')

    def compose(self) -> ComposeResult:
        yield FieldsInputWidget(self.field_infos, self.selector)

    def action_cancel(self) -> None:
        self.dismiss(None)

    @on(DoneMessage)
    def handle_done(self, event: DoneMessage) -> None:
        event.stop()
        self.dismiss(apply_field_values(self.cls_or_instance, self.field_infos))

    @on(CancelMessage)
    def handle_cancel(self, event: CancelMessage) -> None:
        event.stop()
        self.dismiss(None)


class MenuApp(App[None]):
    """Main menu: choose a model class, then class/instance actions.

    Menus are driven with j/k (or arrows), enter selects, ``q`` goes back one
    menu level (and quits from the main menu), Ctrl+Q quits (or cancels an open
    form/picker).
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('q', 'back', 'Back/Quit', show=False),
    ]

    def __init__(self, session: Session, menu_options: Sequence[MenuOption]):
        super().__init__()
        self.session = session
        self.menu_options = list(menu_options)
        self._stack: list[_MenuStep] = []
        self._active_option: MenuOption | None = None
        self._busy = False

    def compose(self) -> ComposeResult:
        yield Label('', id='menu_title')

    async def on_mount(self) -> None:
        # register as the current menu so actions can open embedded forms,
        # no matter whether we got here via main_menu() or run_test()
        global _current_app
        _current_app = self
        self._stack = [_MenuStep(
            title='Models',
            labels=[option.model_class.__name__ for option in self.menu_options],
            payloads=list(self.menu_options),
            on_select=self._select_model,
        )]
        await self._show_step()

    # --- menu stack handling ---

    async def _show_step(self) -> None:
        step = self._stack[-1]
        self.query_one('#menu_title', Label).update(step.title)
        # await the removals: mounting a new radio before the old one is gone
        # would collide on the 'menu_options' id
        for old in list(self.query('#menu_options')):
            await old.remove()
        radio = _VimRadioSet(*step.labels, _CANCEL_LABEL, id='menu_options')
        await self.mount(radio)
        radio.focus()

    async def _push_step(self, step: _MenuStep) -> None:
        self._stack.append(step)
        await self._show_step()

    async def _reset_to_root(self) -> None:
        self._active_option = None
        del self._stack[1:]
        await self._show_step()

    async def _go_back(self) -> None:
        """Pop one menu level, or quit when already at the main menu."""
        if len(self._stack) > 1:
            del self._stack[-1]
            await self._show_step()
        else:
            self.exit()

    async def action_back(self) -> None:
        if self._busy:
            return
        await self._go_back()

    def action_quit(self) -> None:
        # Ctrl+Q cancels an open modal (form/picker) instead of quitting the menu
        screen = self.screen
        if isinstance(screen, (FormScreen, _ChoiceScreen)):
            screen.dismiss(None)
        else:
            self.exit()

    # --- modal helpers used by the actions ---

    async def edit[T: SQLModel](self, cls_or_instance: type[T] | T) -> T | None:
        """Open the sqltui form for ``cls_or_instance`` and return the result."""
        selector = self._active_option.widget_selector if self._active_option else WidgetSelector.default()
        return await self._push_and_wait(FormScreen(cls_or_instance, selector))

    async def choose(self, title: str, labels: list[str], payloads: list[Any]) -> Any:
        """Open a modal radio menu and return the chosen payload (or ``None``)."""
        return await self._push_and_wait(_ChoiceScreen(title, labels, payloads))

    async def _push_and_wait(self, screen: Screen) -> Any:
        """Push ``screen`` and await its dismiss result.

        ``push_screen(..., wait_for_dismiss=True)`` is worker-only and actions
        run in message handlers, so the result is routed through a callback.
        """
        future: asyncio.Future = asyncio.get_running_loop().create_future()

        def resolve(result: Any) -> None:
            if not future.done():
                future.set_result(result)

        await self.push_screen(screen, callback=resolve)
        return await future

    # --- menu flow ---

    async def _select_model(self, option: MenuOption) -> None:
        if not option.class_actions:
            self.notify(f'No class actions for {option.model_class.__name__}', severity='warning')
            return
        self._active_option = option
        await self._push_step(_MenuStep(
            title=f'{option.model_class.__name__}: class actions',
            labels=[_action_name(action) for action in option.class_actions],
            payloads=[(option, action) for action in option.class_actions],
            on_select=self._run_class_action,
        ))

    async def _run_class_action(self, payload: tuple[MenuOption, MenuClassAction]) -> None:
        option, action = payload
        result = action(option.model_class, self.session)
        if inspect.isawaitable(result):
            result = await result
        if isinstance(result, list):
            instances = result
            title = f'{option.model_class.__name__}: {_action_name(action)} ({len(result)} instances)'
        elif isinstance(result, SQLModel):
            instances = [result]
            title = f'{option.model_class.__name__}: {_action_name(action)}'
        else:
            # nothing usable (e.g. cancelled): back to the main menu
            await self._reset_to_root()
            return
        if not option.instance_actions:
            self.notify(f'No instance actions for {option.model_class.__name__}', severity='warning')
            await self._reset_to_root()
            return
        await self._push_step(_MenuStep(
            title=title,
            labels=[_action_name(action) for action in option.instance_actions],
            payloads=[(action, instances) for action in option.instance_actions],
            on_select=self._run_instance_action,
        ))

    async def _run_instance_action(self, payload: tuple[MenuInstanceAction, list[SQLModel]]) -> None:
        action, instances = payload
        for instance in instances:
            result = action(instance, self.session)
            if inspect.isawaitable(result):
                await result
        await self._reset_to_root()

    @on(RadioSet.Changed, '#menu_options')
    def handle_menu_changed(self, event: RadioSet.Changed) -> None:
        # guard re-entrancy: while an action (possibly a form) is running,
        # further selections are ignored
        if self._busy:
            return
        step = self._stack[-1]
        if event.index == len(step.labels):
            # trailing 'cancel' option: go back one step (quit from the main menu)
            asyncio.create_task(self._go_back())
            return
        self._busy = True
        result = step.on_select(step.payloads[event.index])
        if inspect.isawaitable(result):
            # run in a background task: async message handlers are awaited
            # inline by the message pump, so awaiting a screen dismiss result
            # (which needs the pump to stay alive) here would deadlock the app
            asyncio.create_task(self._finish_action(result))
        else:
            self._busy = False

    async def _finish_action(self, awaitable) -> None:
        try:
            await awaitable
        except Exception as exc:  # noqa: BLE001 - surfaced as a toast, not swallowed
            # surface failures instead of swallowing them in the background task,
            # which would otherwise leave the menu stuck with no feedback
            self.notify(f'Action failed: {exc}', severity='error')
        finally:
            self._busy = False

    def on_unmount(self) -> None:
        global _current_app
        if _current_app is self:
            _current_app = None


# the menu currently running, so actions can open embedded forms/pickers;
# set by main_menu() while its app runs
_current_app: MenuApp | None = None


def main_menu(session: Session, menu_options: Sequence[MenuOption] | None = None) -> None:
    """Open the interactive main menu (blocks until the user quits).

    If ``menu_options`` is ``None``, one option per mapped SQLModel class is
    created. Choosing a model class opens its class actions; an action that
    returns an instance (or a list of them) opens an instance action menu that
    runs the chosen action for that instance (or all of them); an action that
    returns nothing goes back to the main menu.
    """
    if menu_options is None:
        menu_options = [MenuOption(mapper.class_) for mapper in SQLModel._sa_registry.mappers]
    # MenuApp registers itself as _current_app on mount (and clears it on
    # unmount), so actions can open embedded forms/pickers while it runs
    MenuApp(session, list(menu_options)).run()
