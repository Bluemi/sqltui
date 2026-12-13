"""Headless end-to-end tests for the :func:`sqltui.main_menu` menu app."""

import asyncio

from sqlalchemy import create_engine
from sqlmodel import Field, Session, SQLModel, select
from textual.widgets import Button, Label, RadioButton, RadioSet

from sqltui.main_menu import (
    FormScreen,
    MenuApp,
    MenuOption,
    _action_name,
    _ChoiceScreen,
    create_new,
    load_from_db,
    save_to_db,
)


class Widget(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(default='w')
    count: int = Field(default=1, ge=0)


def _menu_session():
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _run(app: MenuApp, drive) -> None:
    """Run ``app`` headlessly and let ``drive(pilot)`` steer it."""

    async def run():
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await drive(pilot)

    asyncio.run(run())


# ------------------------------------------------------------- action filtering

def test_menu_option_filters_actions_by_first_parameter():
    option = MenuOption(Widget)
    # class actions take a model class, instance actions an instance
    assert option.class_actions == [create_new, load_from_db]
    assert option.instance_actions == [save_to_db]


def test_action_names_replace_underscores_with_spaces():
    assert _action_name(create_new) == 'create new'
    assert _action_name(save_to_db) == 'save to db'


# ----------------------------------------------------------------- vim bindings

def test_jk_navigation_moves_selection_without_selecting():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget), MenuOption(Widget)])

    async def drive(pilot):
        radio = app.query_one('#menu_options', RadioSet)
        assert radio.pressed_index == -1  # nothing selected until Enter
        await pilot.press('j')
        await pilot.pause()
        assert radio._selected == 1
        await pilot.press('k')
        await pilot.pause()
        assert radio._selected == 0
        # navigation must not trigger any menu action
        assert len(app._stack) == 1
        assert not isinstance(app.screen, (FormScreen, _ChoiceScreen))

    _run(app, drive)


# ------------------------------------------------------------------ main flows

def test_create_then_save_flow():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        # main menu: Widget is preselected -> Enter opens the class action menu
        await pilot.press('enter')
        await pilot.pause()
        # create new, load from db, cancel
        assert len(app.query('#menu_options RadioButton')) == 3

        # 'create new' is the first option -> Enter opens the embedded form
        await pilot.press('enter')
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)

        # edit a value and submit the form
        app.screen.query_one('#text_input').text = 'created'
        await pilot.pause()
        await pilot.click(app.screen.query_one('#done_btn', Button))
        await pilot.pause()

        # the returned instance opens the instance action menu ('save to db', cancel)
        assert not isinstance(app.screen, FormScreen)
        assert len(app.query('#menu_options RadioButton')) == 2

        # Enter saves to the db and returns to the main menu
        await pilot.press('enter')
        await pilot.pause()
        assert len(app._stack) == 1
        assert app.query_one('#menu_title', Label).content == 'Models'

    _run(app, drive)

    widgets = session.exec(select(Widget)).all()
    assert len(widgets) == 1
    assert widgets[0].name == 'created'
    assert widgets[0].id is not None  # committed


def test_load_edit_save_flow():
    session = _menu_session()
    session.add(Widget(name='original'))
    session.commit()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        await pilot.press('enter')  # Widget -> class actions
        await pilot.pause()
        await pilot.press('j')      # vim-style: move to 'load from db'
        await pilot.pause()
        await pilot.press('enter')  # opens the instance picker
        await pilot.pause()
        assert isinstance(app.screen, _ChoiceScreen)

        await pilot.press('enter')  # pick the only instance -> edit form
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)

        app.screen.query_one('#text_input').text = 'edited'
        await pilot.pause()
        await pilot.click(app.screen.query_one('#done_btn', Button))
        await pilot.pause()

        await pilot.press('enter')  # 'save to db' -> back to the main menu
        await pilot.pause()
        assert len(app._stack) == 1

    _run(app, drive)

    widget = session.exec(select(Widget)).one()
    assert widget.name == 'edited'


def test_cancelling_the_form_returns_to_the_main_menu():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        await pilot.press('enter')  # Widget -> class actions
        await pilot.pause()
        await pilot.press('enter')  # 'create new' -> form
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)

        await pilot.press('escape')  # cancel the form
        await pilot.pause()

        # create_new returned None -> straight back to the main menu, app alive
        assert len(app._stack) == 1
        assert not isinstance(app.screen, FormScreen)
        assert app.is_running

    _run(app, drive)

    assert session.exec(select(Widget)).all() == []


def test_ctrl_q_cancels_an_open_form_instead_of_quitting():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        await pilot.press('enter')
        await pilot.pause()
        await pilot.press('enter')
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)

        await pilot.press('ctrl+q')  # cancels the form, not the whole menu
        await pilot.pause()

        assert len(app._stack) == 1
        assert not isinstance(app.screen, FormScreen)
        assert app.is_running

    _run(app, drive)


def test_going_back_with_q_from_a_submenu():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        await pilot.press('enter')  # Widget -> class actions
        await pilot.pause()
        assert len(app._stack) == 2

        await pilot.press('q')      # back to the main menu
        await pilot.pause()
        assert len(app._stack) == 1
        assert app.is_running

    _run(app, drive)


# ------------------------------------------------------------- cancel option

def test_every_menu_has_a_trailing_cancel_option():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        # main menu: Widget + cancel
        main = app.query_one('#menu_options', RadioSet)
        assert main.pressed_index == -1
        assert [b.label.plain for b in main.query(RadioButton)] == ['Widget', 'cancel']

        await pilot.press('enter')  # -> class actions
        await pilot.pause()
        actions = app.query_one('#menu_options', RadioSet)
        assert [b.label.plain for b in actions.query(RadioButton)] == ['create new', 'load from db', 'cancel']

    _run(app, drive)


def test_cancel_option_in_class_actions_goes_back_to_main():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        await pilot.press('enter')  # Widget -> class actions
        await pilot.pause()
        assert len(app._stack) == 2

        # move to the trailing 'cancel' option and select it
        await pilot.press('j')
        await pilot.pause()
        await pilot.press('j')
        await pilot.pause()
        await pilot.press('enter')
        await pilot.pause()

        # back at the main menu, app still running
        assert len(app._stack) == 1
        assert app.is_running
        assert app.query_one('#menu_title', Label).content == 'Models'

    _run(app, drive)


def test_cancel_option_on_main_menu_quits():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        # main menu: [Widget, cancel]; move to 'cancel' and select it
        await pilot.press('j')
        await pilot.pause()
        await pilot.press('enter')
        await pilot.pause()

        assert not app.is_running

    _run(app, drive)


def test_cancel_option_in_picker_returns_to_main():
    session = _menu_session()
    session.add(Widget(name='original'))
    session.commit()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        await pilot.press('enter')  # Widget -> class actions
        await pilot.pause()
        await pilot.press('j')      # -> load from db
        await pilot.pause()
        await pilot.press('enter')  # open the picker
        await pilot.pause()
        assert isinstance(app.screen, _ChoiceScreen)

        # picker labels are str(instance) for each stored row, plus 'cancel'
        widget = session.exec(select(Widget)).one()
        picker = app.screen.query_one('#menu_choices', RadioSet)
        assert [b.label.plain for b in picker.query(RadioButton)] == [str(widget), 'cancel']

        # select the trailing 'cancel' -> dismiss(None), no instance chosen
        await pilot.press('j')
        await pilot.pause()
        await pilot.press('enter')
        await pilot.pause()

        # load_from_db returned None -> back at the main menu, nothing saved
        assert len(app._stack) == 1
        assert not isinstance(app.screen, _ChoiceScreen)
        assert session.exec(select(Widget)).one().name == 'original'

    _run(app, drive)


# ------------------------------------------------------------- feedback / errors

def _notification_messages(app) -> list[str]:
    return [n.message for n in app._notifications]


def test_save_to_db_notifies():
    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget)])

    async def drive(pilot):
        await pilot.press('enter')      # Widget -> class actions
        await pilot.pause()
        await pilot.press('enter')      # 'create new' -> form
        await pilot.pause()
        app.screen.query_one('#text_input').text = 'notified'
        await pilot.pause()
        await pilot.click(app.screen.query_one('#done_btn', Button))
        await pilot.pause()
        await pilot.press('enter')      # 'save to db'
        await pilot.pause()
        assert any('saved to the database' in m for m in _notification_messages(app))

    _run(app, drive)
    assert session.exec(select(Widget)).one().name == 'notified'


def test_failing_action_notifies_instead_of_stalling():
    def make_widget(model_class: type[Widget], session: Session) -> Widget:
        return Widget(name='boom-target')     # class action -> returns an instance

    def explode(instance: Widget, session: Session) -> None:
        raise RuntimeError('kaboom')          # instance action -> always fails

    session = _menu_session()
    app = MenuApp(session, [MenuOption(Widget, actions=[make_widget, explode])])

    async def drive(pilot):
        await pilot.press('enter')      # Widget -> class actions ('make widget')
        await pilot.pause()
        await pilot.press('enter')      # 'make widget' -> instance actions ('explode')
        await pilot.pause()
        await pilot.press('enter')      # 'explode' raises
        await pilot.pause()
        await pilot.pause()
        # the failure surfaces as an error toast instead of being swallowed
        assert any('kaboom' in m for m in _notification_messages(app))
        # the app stays usable and is no longer stuck busy
        assert app.is_running
        assert not app._busy

    _run(app, drive)
