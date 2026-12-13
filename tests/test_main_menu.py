"""Tests for the main menu's automatic PickFromDb loaders and its default actions."""

from sqlmodel import Field, Session, SQLModel, create_engine
from textual.widget import Widget

from sqltui.main_menu import ModelOption, _selector_with_auto_pickers
from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import WidgetBuilder
from sqltui.widget_builder.db import PickFromDb
from sqltui.widget_builder.selector import WidgetSelector


class AutoPickTarget(SQLModel, table=True):
    # unique table name: SQLModel metadata is global across all test modules,
    # so this must not clash with table=True classes in the other tests
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(default='target')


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
