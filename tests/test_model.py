"""Tests for :mod:`sqltui.model`: field introspection, constraints, validity."""

from datetime import date, datetime

import pytest
from sqlalchemy.orm import Mapped
from sqlmodel import Field, Relationship, SQLModel

from sqltui.model import (
    FieldConstraints,
    RelationshipType,
    get_class_fields,
    get_field_constraints,
    is_nullable,
)


# ---------------------------------------------------------------- is_nullable

@pytest.mark.parametrize('tp,expected', [
    (None, True),
    (type(None), True),
    (str, False),
    (int, False),
    (str | None, True),
    (int | str, False),
    (Mapped[int | None], True),
    (Mapped[str], False),
])
def test_is_nullable(tp, expected):
    assert is_nullable(tp) is expected


# ---------------------------------------------------------- FieldConstraints

def test_no_constraints_accepts_anything():
    c = FieldConstraints()
    assert c.check('') is None
    assert c.check(123) is None
    assert c.check(None) is None


def test_none_and_bool_always_pass():
    c = FieldConstraints(min_length=5, gt=10)
    assert c.check(None) is None
    assert c.check(True) is None


def test_string_length():
    c = FieldConstraints(min_length=2, max_length=4)
    assert c.check('abc') is None
    assert 'at least 2' in c.check('a')
    assert 'at most 4' in c.check('abcde')


def test_text_like_mapping_checks_each_entry():
    c = FieldConstraints(max_length=3)
    assert c.check({'en': 'abc'}) is None
    assert c.check({'en': 'abcd', 'de': 'x'}) is not None


def test_other_mapping_checks_item_count():
    c = FieldConstraints(max_length=2)
    assert c.check({'a': 1, 'b': 2}) is None
    assert c.check({'a': 1, 'b': 2, 'c': 3}) is not None


def test_number_bounds():
    c = FieldConstraints(gt=0, le=10)
    assert c.check(5) is None
    assert c.check(0) is not None
    assert c.check(10) is None
    assert c.check(11) is not None


def test_multiple_of():
    c = FieldConstraints(multiple_of=0.1)
    # decimal arithmetic keeps 0.3 % 0.1 == 0 exact
    assert c.check(0.3) is None
    assert c.check(0.35) is not None


def test_max_digits_and_decimal_places():
    assert FieldConstraints(max_digits=4).check(12.34) is None
    assert FieldConstraints(max_digits=3).check(12.34) is not None
    assert FieldConstraints(decimal_places=2).check(1.23) is None
    assert FieldConstraints(decimal_places=2).check(1.234) is not None


def test_date_bounds():
    c = FieldConstraints(ge=date(2026, 1, 1))
    assert c.check(date(2026, 6, 1)) is None
    assert c.check(date(2025, 1, 1)) is not None


def test_incommensurable_bounds_are_skipped():
    # datetime vs date comparison raises TypeError; the constraint cannot be
    # checked and must be skipped instead of crashing
    c = FieldConstraints(le=date(2026, 1, 1))
    assert c.check(datetime(2026, 6, 1)) is None


# ------------------------------------------------------ get_field_constraints

class Constrained(SQLModel):
    name: str = Field(min_length=2, max_length=8)
    age: int = Field(default=0, ge=0, le=120)


def test_get_field_constraints():
    c = get_field_constraints(Constrained.model_fields['name'])
    assert (c.min_length, c.max_length) == (2, 8)
    c = get_field_constraints(Constrained.model_fields['age'])
    assert (c.ge, c.le) == (0, 120)


# --------------------------------------------------------- get_class_fields

# Gadget must be defined before Part: SQLModel cannot resolve a bare
# ``Gadget | None`` forward reference, but ``list[Part]`` inside Gadget works.
class Gadget(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(default='gadget')
    count: int = Field(default=0, ge=0)
    parts: list[Part] = Relationship(back_populates='gadget')


class Part(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(default='part')
    gadget_id: int | None = Field(default=None, foreign_key='gadget.id')
    gadget: Gadget | None = Relationship(back_populates='parts')


class WithFactory(SQLModel):
    items: list[int] = Field(default_factory=lambda: [1, 2])


def test_pk_and_fk_are_skipped():
    assert set(get_class_fields(Gadget)) == {'title', 'count', 'parts'}
    assert set(get_class_fields(Part)) == {'name', 'gadget'}


def test_class_defaults_and_relationship_types():
    fields = get_class_fields(Gadget)
    assert fields['title'].current_value == 'gadget'
    assert fields['count'].current_value == 0
    assert fields['parts'].relationship_type is RelationshipType.MANY
    # MANY relationships start as an empty list
    assert fields['parts'].current_value == []

    part_fields = get_class_fields(Part)
    assert part_fields['gadget'].relationship_type is RelationshipType.SINGLE
    # SINGLE relationships stay None until edited
    assert part_fields['gadget'].current_value is None
    assert part_fields['gadget'].back_populates == 'parts'


def test_instance_values_are_used():
    fields = get_class_fields(Gadget(title='mine', count=3))
    assert fields['title'].current_value == 'mine'
    assert fields['count'].current_value == 3


def test_exclude():
    fields = get_class_fields(Gadget, exclude={'title', 'parts'})
    assert set(fields) == {'count'}


def test_name_prefix():
    fields = get_class_fields(Gadget, 'outer')
    assert fields['title'].name == 'title'
    assert fields['title'].full_name == 'outer.title'


def test_default_factory():
    fields = get_class_fields(WithFactory)
    assert fields['items'].current_value == [1, 2]


# ------------------------------------------------------- TuiFieldInfo validity

def test_required_field_without_value_is_invalid():
    class Required(SQLModel):
        label: str

    assert get_class_fields(Required)['label'].is_valid is False


def test_optional_none_is_valid():
    class Opt(SQLModel):
        maybe: str | None

    assert get_class_fields(Opt)['maybe'].is_valid is True


def test_constraint_violation_makes_field_invalid():
    class Bounded(SQLModel):
        n: int = Field(default=0, ge=5)

    info = get_class_fields(Bounded)['n']
    assert info.is_valid is False
    info.current_value = 5
    assert info.is_valid is True


def test_relationship_fields_are_always_valid():
    fields = get_class_fields(Gadget)
    assert fields['parts'].is_valid is True