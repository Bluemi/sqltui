import asyncio
import os
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor

from sqlmodel import SQLModel
from textual import on
from textual.app import App, ComposeResult
from textual.pilot import Pilot
from textual.widgets import Button

from .model import TuiFieldInfo, describe_instance, get_class_fields
from .widget_builder.fields import (
    CancelMessage,
    DisplayFieldWidget,
    DoneMessage,
    FallbackDisplayer,
    FieldsInputWidget,
    create_display_widget,
)
from .widget_builder.selector import WidgetSelector

__all__ = [
    'CancelMessage',
    'DisplayFieldWidget',
    'DoneMessage',
    'FallbackDisplayer',
    'FieldInputApp',
    'FieldsInputWidget',
    'build',
    'create_display_widget',
]

# setting SQLTUI_HEADLESS to a truthy value makes build() run headless without
# passing headless=True; an explicit headless argument always wins
_HEADLESS_ENV = 'SQLTUI_HEADLESS'
_FALSY_VALUES = ('', '0', 'false', 'no')


def _env_headless() -> bool:
    return os.environ.get(_HEADLESS_ENV, '').strip().lower() not in _FALSY_VALUES


class FieldInputApp[T](App[T]):
    def __init__(self, fields: dict[str, TuiFieldInfo], loaders: WidgetSelector, title: str | None = None):
        super().__init__()
        self.root = FieldsInputWidget(fields, loaders, title)
        self.cancelled = False

    def compose(self) -> ComposeResult:
        yield self.root

    @on(DoneMessage)
    def handle_done_message(self, _message: DoneMessage):
        self.exit()

    @on(CancelMessage)
    def handle_cancel_message(self, _message: CancelMessage):
        self.cancelled = True
        self.exit()

    async def action_quit(self) -> None:
        # Ctrl+Q quits through App's priority binding; treat it like the
        # Cancel button so build() returns None instead of a half-edited result
        self.cancelled = True
        self.exit()


async def _run_headless(app: FieldInputApp, on_ready: Callable[[Pilot], Awaitable[None]] | None) -> None:
    async with app.run_test(size=(80, 24)) as pilot:
        if on_ready is not None:
            await on_ready(pilot)
            # let messages on_ready triggered (typed text, clicks, ...) settle
            # before inspecting the form, so e.g. the Done button reflects the
            # latest values
            await pilot.pause()
        if app.cancelled or not app.is_running:
            # on_ready already ended the app (Done or Cancel button)
            return
        done_btn = app.query_one('#done_btn', Button)
        if not done_btn.disabled:
            await pilot.click('#done_btn')
        else:
            # invalid values don't block a headless build; the instance is
            # returned as-is and the caller can assert on field validity
            app.exit()


def _run_headless_sync(app: FieldInputApp, on_ready: Callable[[Pilot], Awaitable[None]] | None) -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(_run_headless(app, on_ready))
    else:
        # already inside a running event loop (e.g. an async test): the form
        # runs in a worker thread with its own loop while this thread blocks
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(asyncio.run, _run_headless(app, on_ready)).result()


def _form_title(cls_or_instance: type[SQLModel] | SQLModel) -> str:
    """Default header for :func:`build`: ``New <Model>`` when a class is being
    filled in, ``Edit <Model>: <instance>`` when an existing instance is."""
    if isinstance(cls_or_instance, SQLModel):
        return f'Edit {type(cls_or_instance).__name__}: {describe_instance(cls_or_instance)}'
    return f'New {cls_or_instance.__name__}'


def build[T: SQLModel](
        cls_or_instance: type[T] | T,
        selector: WidgetSelector | None = None,
        headless: bool | None = None,
        on_ready: Callable[[Pilot], Awaitable[None]] | None = None,
        title: str | None = None,
) -> T | None:
    """Render an interactive form for ``cls_or_instance`` and return the result.

    Returns the edited instance (values written back for instances, a new
    instance constructed from the collected values for classes), or ``None``
    when the user cancels (Cancel button or Ctrl+Q).

    The form is headed by ``title``: by default ``New <Model>`` for a class and
    ``Edit <Model>: <instance>`` (its ``str()``) for an instance, so it is
    visible whether a fresh instance is being created or an existing one
    edited. An empty ``title`` hides the header.

    Headless mode (``headless=True``, or the ``SQLTUI_HEADLESS`` environment
    variable set to a truthy value) runs the form without a terminal, for
    tests and scripts. An optional ``on_ready`` coroutine is awaited with the
    app's :class:`~textual.pilot.Pilot` once the form is mounted, so a test
    can drive the UI (type values, click loaders, ...). Afterwards the form
    clicks Done and the result is returned; invalid values do not block the
    build. ``on_ready`` requires headless mode. Headless builds work both
    from sync code and from inside a running event loop.
    """
    if headless is None:
        headless = _env_headless()
    if on_ready is not None and not headless:
        raise ValueError('on_ready requires headless mode')

    selector = selector or WidgetSelector.default()

    field_infos = get_class_fields(cls_or_instance, '')

    app = FieldInputApp(field_infos, selector, _form_title(cls_or_instance) if title is None else title)
    if headless:
        _run_headless_sync(app, on_ready)
    else:
        app.run(headless=False)

    if app.cancelled:
        return None

    if isinstance(cls_or_instance, SQLModel):
        for name, field_info in field_infos.items():
            setattr(cls_or_instance, name, field_info.current_value)
    else:
        data = {name: field_info.current_value for name, field_info in field_infos.items()}
        cls_or_instance = cls_or_instance(**data)

    return cls_or_instance
