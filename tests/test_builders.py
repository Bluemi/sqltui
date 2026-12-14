"""Tests for widget selection: builders' ``can_load`` logic and the selector."""

from datetime import date, datetime, time

from sqlmodel import SQLModel
from textual.widgets import Label

from sqltui.model import FieldConstraints, RelationshipType, TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import CustomWidget
from sqltui.widget_builder.booleans import BoolInput
from sqltui.widget_builder.dates import (
    DateInput,
    DateSelect,
    DateTimeInput,
    TimeInput,
)
from sqltui.widget_builder.db import PickFromDb
from sqltui.widget_builder.fields import (
    DisplayFieldWidget,
    FallbackDisplayer,
    create_display_widget,
)
from sqltui.widget_builder.multi_lang_str import (
    DEFAULT_TEXT_SUFFIXES,
    LoadFromDir,
    MultiLangStr,
    MultiLangText,
)
from sqltui.widget_builder.numbers import NumberInput
from sqltui.widget_builder.relationship import (
    RelationshipMany,
    RelationshipSingle,
)
from sqltui.widget_builder.selector import WidgetSelector
from sqltui.widget_builder.text import LoadTextFromFile, TextInput


def make_field_info(
        field_type: type,
        *,
        current_value=None,
        constraints: FieldConstraints | None = None,
        relationship_type: RelationshipType = RelationshipType.NONE,
        name: str = 'field',
        full_name: str | None = None,
) -> TuiFieldInfo:
    return TuiFieldInfo(
        name=name,
        title=None,
        full_name=full_name if full_name is not None else name,
        field_type=field_type,
        relationship_type=relationship_type,
        current_value=current_value,
        constraints=constraints or FieldConstraints(),
    )


# ------------------------------------------------------------ can_load per type

def test_text_builder():
    b = TextInput()
    assert b.can_load(make_field_info(str))
    assert b.can_load(make_field_info(str | None))
    assert not b.can_load(make_field_info(int))


def test_number_builder():
    b = NumberInput()
    assert b.can_load(make_field_info(int))
    assert b.can_load(make_field_info(float))
    assert b.can_load(make_field_info(int | None))
    assert not b.can_load(make_field_info(str))
    # the int variant only accepts integer types
    int_builder = NumberInput(number_type='int')
    assert int_builder.can_load(make_field_info(int))
    assert not int_builder.can_load(make_field_info(float))


def test_bool_builder():
    b = BoolInput()
    assert b.can_load(make_field_info(bool))
    assert not b.can_load(make_field_info(int))


def test_date_builders():
    assert DateInput().can_load(make_field_info(date))
    assert not DateInput().can_load(make_field_info(datetime))
    assert DateTimeInput().can_load(make_field_info(datetime))
    assert not DateTimeInput().can_load(make_field_info(date))
    assert TimeInput().can_load(make_field_info(time))
    assert not TimeInput().can_load(make_field_info(datetime))


def test_multilang_builder():
    assert MultiLangText().can_load(make_field_info(MultiLangStr))
    assert not MultiLangText().can_load(make_field_info(str))


def test_multilang_builder_languages():
    # defaults to the module's DEFAULT_LANGUAGES
    assert MultiLangText().languages == ('en', 'de-informal')
    b = MultiLangText(languages=['fr', 'es'])
    assert b.languages == ('fr', 'es')
    assert b.can_load(make_field_info(MultiLangStr))


def test_load_from_dir_builder():
    b = LoadFromDir('/texts')
    assert b.can_load(make_field_info(MultiLangStr))
    # X | None unions match too
    assert b.can_load(make_field_info(MultiLangStr | None))
    # plain string fields don't (LoadTextFromFile loads those)
    assert not b.can_load(make_field_info(str))
    # defaults to the module's DEFAULT_TEXT_SUFFIXES
    assert b.suffixes == DEFAULT_TEXT_SUFFIXES
    # suffix spellings are normalized; matching is case-insensitive
    assert LoadFromDir('/texts', suffixes=['TXT', '.md']).suffixes == frozenset({'.txt', '.md'})


def test_select_date_builder():
    assert DateSelect(list).can_load(make_field_info(datetime))
    assert not DateSelect(list).can_load(make_field_info(date))


def test_load_text_from_file_builder():
    assert LoadTextFromFile().can_load(make_field_info(str))
    assert not LoadTextFromFile().can_load(make_field_info(int))


def test_relationship_builders():
    many = make_field_info(object, relationship_type=RelationshipType.MANY)
    single = make_field_info(object, relationship_type=RelationshipType.SINGLE)
    plain = make_field_info(str)
    assert RelationshipMany().can_load(many)
    assert not RelationshipMany().can_load(single)
    assert RelationshipSingle().can_load(single)
    assert not RelationshipSingle().can_load(many)
    assert not RelationshipSingle().can_load(plain)


class _DbTarget(SQLModel):
    """Non-table model standing in for a related class in can_load tests."""


class _OtherDbTarget(SQLModel):
    """A second non-table model, to assert pickers don't match other models."""


def test_pick_from_db_builder():
    # the session is only used by build_widget; can_load inspects the field alone
    b = PickFromDb(None, _DbTarget)
    single = make_field_info(_DbTarget, relationship_type=RelationshipType.SINGLE)
    assert b.can_load(single)
    # X | None unions match too
    assert b.can_load(make_field_info(_DbTarget | None, relationship_type=RelationshipType.SINGLE))
    # MANY relationships match as well (field_type is the related class);
    # the picker multi-selects and appends for those
    assert b.can_load(make_field_info(_DbTarget, relationship_type=RelationshipType.MANY))
    # other models and plain fields don't match
    assert not b.can_load(make_field_info(str))
    assert not PickFromDb(None, _OtherDbTarget).can_load(single)


# ------------------------------------------------------------- can_load_type

def test_can_load_type_nonstrict():
    b = TextInput()
    # a union including None still matches on its non-None members
    assert b.can_load_type(make_field_info(str | None), {str})
    # non-strict: an overlap is enough
    assert b.can_load_type(make_field_info(str), {str, int})


def test_can_load_type_strict():
    b = TextInput()
    assert b.can_load_type(make_field_info(str), {str}, strict=True)
    assert not b.can_load_type(make_field_info(str), {str, int}, strict=True)


# ---------------------------------------------------------------- for_field

def test_for_field_restricts_to_named_fields():
    b = TextInput().for_field('title')
    assert b.can_load(make_field_info(str, name='title'))
    assert not b.can_load(make_field_info(str, name='other', full_name='outer.other'))
    # a set of names works too; matching is on full_name, so nested fields
    # need their prefixed name
    b2 = TextInput().for_field({'a', 'b'})
    assert b2.can_load(make_field_info(str, name='b', full_name='b'))
    assert not b2.can_load(make_field_info(str, name='b', full_name='outer.b'))
    assert not b2.can_load(make_field_info(str, name='c', full_name='c'))


# ---------------------------------------------------- custom builders / selector

def _dummy(name: str) -> CustomWidget:
    return CustomWidget(name, lambda f: False, lambda f: Label(name))


def test_custom_widget_builder():
    b = CustomWidget('Cust', lambda f: f.field_type is int, lambda f: Label('x'))
    assert b.name() == 'Cust'
    assert b.can_load(make_field_info(int))
    assert not b.can_load(make_field_info(str))
    assert isinstance(b.build_widget(make_field_info(int), WidgetSelector.default()), Label)


def test_selector_append_and_prepend_order():
    s = WidgetSelector.default()
    s.with_displayer(_dummy('A'))
    s.with_displayer(_dummy('B'), append=False)
    # prepended first, appended last; the defaults stay in between
    assert s.displayer[0].name() == 'B'
    assert s.displayer[-1].name() == 'A'

    s.with_loader(_dummy('L1'))
    s.with_loader(_dummy('L2'), append=False)
    # the default selector ships no loaders, so the dummies are the only ones
    assert [l.name() for l in s.field_loader] == ['L2', 'L1']


def test_default_selector_is_fresh_each_call():
    s = WidgetSelector.default()
    s.with_displayer(_dummy('A'))
    assert 'A' not in [d.name() for d in WidgetSelector.default().displayer]


def test_default_selector_passes_languages_to_multilang_builder():
    s = WidgetSelector.default(languages=['fr', 'es'])
    b = next(d for d in s.displayer if isinstance(d, MultiLangText))
    assert b.languages == ('fr', 'es')


# --------------------------------------------------- displayer selection in form

def test_create_display_widget_picks_first_matching_displayer():
    info = make_field_info(str)
    widget = create_display_widget(info, WidgetSelector.default())
    assert isinstance(widget, DisplayFieldWidget)
    assert isinstance(widget.displayer, TextInput)


def test_create_display_widget_falls_back():
    info = make_field_info(str)
    widget = create_display_widget(info, WidgetSelector([], []))
    assert isinstance(widget, DisplayFieldWidget)
    assert isinstance(widget.displayer, FallbackDisplayer)