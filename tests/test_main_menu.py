"""Tests for the main menu's automatic PickFromDb loaders and its default actions."""

from sqlmodel import Field, Session, SQLModel, create_engine, select
from textual.widget import Widget

from sqltui.main_menu import ModelOption, _selector_with_auto_pickers, delete, main_menu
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


def test_default_actions_use_option_selector(monkeypatch):
    captured: list[tuple[object, WidgetSelector | None]] = []

    def fake_build(target, selector=None):
        captured.append((target, selector))

    monkeypatch.setattr('sqltui.main_menu.build', fake_build)
    with _session() as session:
        custom = WidgetSelector.default().with_loader(MarkerLoader())
        option = ModelOption(AutoPickTarget, custom)
        edit = next(a for a in option.instance_actions if a.__name__ == 'edit')
        create_new = next(a for a in option.class_actions if a.__name__ == 'create_new')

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


def test_instance_summary_is_one_truncated_line():
    assert describe_instance(AutoPickTarget(name='a  b\n c')) == 'a b c'
    summary = describe_instance(AutoPickTarget(name='y ' * 60))
    assert len(summary) == 48 and summary.endswith('…')


def test_instance_action_menu_shows_the_instance(monkeypatch):
    def pick(class_: type[AutoPickTarget], session: Session) -> AutoPickTarget | None:
        return AutoPickTarget(name='Hypo')

    titles: list[str] = []
    option = ModelOption(AutoPickTarget, actions=[pick, delete])

    def fake_run_choice_app(title: str, options):
        titles.append(title)
        # model menu -> the option, class-action menu -> pick, instance menu -> cancel
        return option if len(titles) == 1 else pick if len(titles) == 2 else None

    monkeypatch.setattr('sqltui.main_menu._run_choice_app', fake_run_choice_app)
    with _session() as session:
        main_menu(session, [option])

    assert titles[0] == 'Choose a model'
    assert titles[1] == 'AutoPickTarget class actions'
    # the third menu is the instance-action menu: it names the instance at hand
    assert titles[2] == 'AutoPickTarget actions: Hypo'


def test_instance_action_menu_counts_a_list_of_instances(monkeypatch):
    def pick_many(class_: type[AutoPickTarget], session: Session) -> list[AutoPickTarget]:
        return [AutoPickTarget(name='a'), AutoPickTarget(name='b')]

    titles: list[str] = []
    option = ModelOption(AutoPickTarget, actions=[pick_many, delete])

    def fake_run_choice_app(title: str, options):
        titles.append(title)
        return option if len(titles) == 1 else pick_many if len(titles) == 2 else None

    monkeypatch.setattr('sqltui.main_menu._run_choice_app', fake_run_choice_app)
    with _session() as session:
        main_menu(session, [option])

    assert titles[2] == 'AutoPickTarget actions (2 instances)'
