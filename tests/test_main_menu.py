"""Tests for the main menu: its automatic PickFromDb loaders, its default
actions and the context each menu shows (stored counts, instance listings,
notes about the previous step, delete confirmations)."""

from sqlmodel import Field, Session, SQLModel, create_engine, select
from textual.widget import Widget

from sqltui.main_menu import (
    ModelOption,
    _instance_line,
    _selector_with_auto_pickers,
    delete,
    main_menu,
)
from sqltui.model import TuiFieldInfo, describe_instance
from sqltui.widget_builder.base_widget_builder import WidgetBuilder
from sqltui.widget_builder.db import PickFromDb
from sqltui.widget_builder.selector import WidgetSelector


class AutoPickTarget(SQLModel, table=True):
    # unique table name: SQLModel metadata is global across all test modules,
    # so this must not clash with table=True classes in the other tests
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(default='target')

    def __str__(self) -> str:
        return self.name


class MarkerLoader(WidgetBuilder):
    """A loader that never matches; only exists to prove that a custom
    selector's own loaders survive the automatic picker augmentation."""

    def name(self) -> str:
        return 'marker'

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return False

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        raise NotImplementedError


def _session() -> Session:
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _action(actions, name: str):
    return next(action for action in actions if action.__name__ == name)


class MenuRecorder:
    """Stands in for :func:`sqltui.main_menu._run_choice_app`: records every
    menu and answers the ones listed in ``answers`` (menus not listed cancel)."""

    def __init__(self, answers: dict[int, object]):
        self.answers = answers
        # one entry per menu: (title, option labels, context line, note line)
        self.menus: list[tuple[str, tuple[str, ...], str | None, str | None]] = []

    def __call__(self, title: str, options, context: str | None = None, note: str | None = None):
        self.menus.append((title, tuple(label for label, _value in options), context, note))
        return self.answers.get(len(self.menus))

    @property
    def titles(self) -> list[str]:
        return [menu[0] for menu in self.menus]


def _install(monkeypatch, answers: dict[int, object]) -> MenuRecorder:
    recorder = MenuRecorder(answers)
    monkeypatch.setattr('sqltui.main_menu._run_choice_app', recorder)
    return recorder


# ------------------------------------------------------- automatic PickFromDb

def test_auto_pickers_cover_every_mapped_model():
    selector = WidgetSelector.default()
    with _session() as session:
        augmented = _selector_with_auto_pickers(selector, session)
        pickers = [loader for loader in augmented.field_loader if isinstance(loader, PickFromDb)]
        # noinspection protected-member
        mapped = {mapper.class_ for mapper in SQLModel._sa_registry.mappers}
        # every mapped class is covered exactly once, appended after the
        # (empty) manual loaders
        assert {picker.model for picker in pickers} == mapped
        assert len(pickers) == len(mapped)
        # the original selector is left untouched, the displayers carry over
        assert selector.field_loader == []
        assert augmented.displayer == selector.displayer


def test_auto_pickers_keep_manual_loaders_first():
    with _session() as session:
        manual = PickFromDb(session, AutoPickTarget)
        selector = WidgetSelector.default().with_loader(manual)
        augmented = _selector_with_auto_pickers(selector, session)
        pickers = [loader for loader in augmented.field_loader if isinstance(loader, PickFromDb)]
        # the manually registered one isn't duplicated and keeps priority
        assert pickers[0] is manual
        assert [picker.model for picker in pickers].count(AutoPickTarget) == 1


# ------------------------------------------------------------ default actions

def test_default_actions_use_option_selector(monkeypatch):
    captured: list[tuple[object, WidgetSelector | None]] = []

    def fake_build(target, selector=None):
        captured.append((target, selector))

    monkeypatch.setattr('sqltui.main_menu.build', fake_build)
    with _session() as session:
        custom = WidgetSelector.default().with_loader(MarkerLoader())
        option = ModelOption(AutoPickTarget, custom)
        edit = _action(option.instance_actions, 'edit')
        create_new = _action(option.class_actions, 'create_new')

        instance = AutoPickTarget()
        assert edit(instance, session) is None
        target, selector = captured[-1]
        assert target is instance
        # the option's selector is used (a fresh augmented copy), with the
        # custom loader preserved and the automatic pickers appended
        assert selector is not custom
        assert any(isinstance(loader, MarkerLoader) for loader in selector.field_loader)
        pickers = [loader for loader in selector.field_loader if isinstance(loader, PickFromDb)]
        assert any(picker.model is AutoPickTarget for picker in pickers)
        # the option's own selector stays untouched
        assert not any(isinstance(loader, PickFromDb) for loader in custom.field_loader)

        assert create_new(AutoPickTarget, session) is None
        assert captured[-1][0] is AutoPickTarget


def test_default_actions_without_a_save_action():
    option = ModelOption(AutoPickTarget)
    # edit/create_new save on their own, so no explicit save action is offered
    assert [a.__name__ for a in option.instance_actions] == ['edit', 'delete']
    assert [a.__name__ for a in option.class_actions] == ['create_new', 'load_from_db']


def test_edit_commits_the_edited_instance(monkeypatch):
    def fake_build(target, selector=None):
        target.name = 'edited'
        return target

    monkeypatch.setattr('sqltui.main_menu.build', fake_build)
    with _session() as session:
        instance = AutoPickTarget(name='original')
        session.add(instance)
        session.commit()

        edit = _action(ModelOption(AutoPickTarget).instance_actions, 'edit')
        assert edit(instance, session) is instance
        # a rollback drops everything not committed: what survives is what was stored
        session.rollback()
        session.refresh(instance)
        assert instance.name == 'edited'


def test_create_new_stores_the_new_instance(monkeypatch):
    monkeypatch.setattr('sqltui.main_menu.build', lambda cls, selector=None: cls(name='fresh'))
    with _session() as session:
        create_new = _action(ModelOption(AutoPickTarget).class_actions, 'create_new')
        created = create_new(AutoPickTarget, session)
        assert created is not None
        session.rollback()
        assert [instance.name for instance in session.exec(select(AutoPickTarget)).all()] == ['fresh']


def test_a_cancelled_form_stores_nothing(monkeypatch):
    monkeypatch.setattr('sqltui.main_menu.build', lambda target, selector=None: None)
    with _session() as session:
        option = ModelOption(AutoPickTarget)
        assert _action(option.instance_actions, 'edit')(AutoPickTarget(), session) is None
        assert _action(option.class_actions, 'create_new')(AutoPickTarget, session) is None
        assert session.exec(select(AutoPickTarget)).all() == []


# ------------------------------------------------------ menu titles and lines

def test_instance_summary_is_one_truncated_line():
    assert describe_instance(AutoPickTarget(name='a  b\n c')) == 'a b c'
    summary = describe_instance(AutoPickTarget(name='y ' * 60))
    assert len(summary) == 48 and summary.endswith('…')


def test_menus_count_the_stored_instances(monkeypatch):
    menus = _install(monkeypatch, {1: None})
    option = ModelOption(AutoPickTarget)
    with _session() as session:
        session.add_all([AutoPickTarget(name='a'), AutoPickTarget(name='b')])
        session.commit()
        main_menu(session, [option])

    # the model menu entry counts, so an empty table is visible before choosing
    assert menus.menus[0][1] == ('AutoPickTarget (2 stored)',)


def test_class_action_menu_counts_the_stored_instances(monkeypatch):
    menus = _install(monkeypatch, {1: ModelOption(AutoPickTarget), 2: None, 3: None})
    with _session() as session:
        session.add(AutoPickTarget())
        session.commit()
        main_menu(session, [ModelOption(AutoPickTarget)])

    assert menus.titles[1] == 'AutoPickTarget class actions (1 stored)'


def test_instance_action_menu_shows_the_instance(monkeypatch):
    def pick(class_: type[AutoPickTarget], session: Session) -> AutoPickTarget | None:
        return AutoPickTarget(name='Hypo')

    option = ModelOption(AutoPickTarget, actions=[pick, delete])
    menus = _install(monkeypatch, {1: option, 2: pick, 3: None, 4: None})
    with _session() as session:
        main_menu(session, [option])

    assert menus.titles[0] == 'Choose a model'
    assert menus.titles[2] == 'AutoPickTarget actions: Hypo'
    # a single instance needs no extra context line
    assert menus.menus[2][2] is None


def test_instance_action_menu_lists_the_instances_of_a_list(monkeypatch):
    def pick_many(class_: type[AutoPickTarget], session: Session) -> list[AutoPickTarget]:
        return [AutoPickTarget(name=name) for name in ('a', 'b', 'c')]

    option = ModelOption(AutoPickTarget, actions=[pick_many, delete])
    menus = _install(monkeypatch, {1: option, 2: pick_many, 3: None, 4: None})
    with _session() as session:
        main_menu(session, [option])

    assert menus.titles[2] == 'AutoPickTarget actions (3 instances)'
    # the context line says which ones
    assert menus.menus[2][2] == 'a, b, c'


def test_long_instance_lists_are_shortened():
    line = _instance_line([AutoPickTarget(name=name) for name in 'abcdefghij'])
    assert line == 'a, b, c, d, e, +5 more'


def test_the_next_menu_reports_what_a_form_did(monkeypatch):
    option = ModelOption(AutoPickTarget)
    create_new = _action(option.class_actions, 'create_new')

    # a form ended with Done: the note names what was saved
    monkeypatch.setattr('sqltui.main_menu.build', lambda cls, selector=None: AutoPickTarget(name='Fresh'))
    menus = _install(monkeypatch, {1: option, 2: create_new, 3: None, 4: None})
    with _session() as session:
        main_menu(session, [option])
    # create_new returns the instance, so the instance-action menu carries the note
    assert menus.titles[2] == 'AutoPickTarget actions: Fresh'
    assert menus.menus[2][3] == 'Saved "Fresh"'

    # a cancelled form: nothing was stored, and the menu says so
    monkeypatch.setattr('sqltui.main_menu.build', lambda cls, selector=None: None)
    menus = _install(monkeypatch, {1: option, 2: create_new, 3: None})
    with _session() as session:
        main_menu(session, [option])
    assert menus.menus[2][3] == 'Cancelled — nothing stored'


def test_load_from_db_counts_its_choices_and_reports_an_empty_table(monkeypatch):
    option = ModelOption(AutoPickTarget)
    load = _action(option.class_actions, 'load_from_db')

    menus = _install(monkeypatch, {1: option, 2: load, 3: None})
    with _session() as session:
        main_menu(session, [option])

    # nothing stored: the note on the model menu explains the jump back
    assert menus.menus[1][3] is None
    assert menus.menus[2][3] == 'No AutoPickTarget stored yet'

    menus = _install(monkeypatch, {1: option, 2: load, 3: None, 4: None})
    with _session() as session:
        session.add_all([AutoPickTarget(name='a'), AutoPickTarget(name='b')])
        session.commit()
        main_menu(session, [option])

    assert menus.titles[2] == 'Choose a AutoPickTarget (2 stored)'


# ------------------------------------------------------------------ deleting

def test_delete_asks_before_removing_the_instance(monkeypatch):
    def pick(class_: type[AutoPickTarget], session: Session) -> AutoPickTarget | None:
        return session.exec(select(AutoPickTarget)).first()

    option = ModelOption(AutoPickTarget, actions=[pick, delete])
    # menu 4 is the confirmation: answering it runs the delete
    menus = _install(monkeypatch, {1: option, 2: pick, 3: delete, 4: True, 5: None})
    with _session() as session:
        instance = AutoPickTarget(name='Hypo')
        session.add(instance)
        session.commit()

        main_menu(session, [option])

        assert menus.titles[3] == 'Delete "Hypo"?'
        assert menus.menus[3][1] == ('Delete',)
        # the note on the model menu reports it
        assert menus.menus[4][3] == 'Deleted "Hypo"'
        assert session.exec(select(AutoPickTarget)).all() == []


def test_a_declined_confirmation_removes_nothing(monkeypatch):
    def pick(class_: type[AutoPickTarget], session: Session) -> AutoPickTarget | None:
        return session.exec(select(AutoPickTarget)).first()

    option = ModelOption(AutoPickTarget, actions=[pick, delete])
    # menu 4 cancels the confirmation, menu 5 the instance menu, menu 6 the model menu
    menus = _install(monkeypatch, {1: option, 2: pick, 3: delete, 4: None, 5: None, 6: None})
    with _session() as session:
        instance = AutoPickTarget(name='Hypo')
        session.add(instance)
        session.commit()

        main_menu(session, [option])

        assert menus.titles[4] == 'AutoPickTarget actions: Hypo'
        assert menus.menus[4][3] == 'Delete cancelled'
        assert [found.name for found in session.exec(select(AutoPickTarget)).all()] == ['Hypo']


def test_a_bulk_delete_asks_once_about_all_instances(monkeypatch):
    def pick_many(class_: type[AutoPickTarget], session: Session) -> list[AutoPickTarget]:
        return list(session.exec(select(AutoPickTarget)).all())

    option = ModelOption(AutoPickTarget, actions=[pick_many, delete])
    menus = _install(monkeypatch, {1: option, 2: pick_many, 3: delete, 4: True, 5: None})
    with _session() as session:
        session.add_all([AutoPickTarget(name=name) for name in 'abc'])
        session.commit()

        main_menu(session, [option])

        # one prompt for all three, naming them
        assert menus.titles[3] == 'Delete these 3 AutoPickTargets?'
        assert menus.menus[3][2] == 'a, b, c'
        # delete ran once per instance, not once per prompt
        assert len(menus.menus) == 5
        assert menus.menus[4][3] == 'Deleted 3 AutoPickTargets'
        assert session.exec(select(AutoPickTarget)).all() == []
