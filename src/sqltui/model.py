import copy
import operator
import types
from collections.abc import Callable, Mapping, MutableMapping
from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Union, get_args, get_origin

from pydantic_core import PydanticUndefined
from sqlalchemy import inspect
from sqlalchemy.orm import Mapped
from sqlmodel import SQLModel
from sqlmodel.main import FieldInfo


class RelationshipType(Enum):
    NONE = 0
    SINGLE = 1
    MANY = 2


def describe_instance(instance: SQLModel, limit: int = 48) -> str:
    """Short one-line description of ``instance``, for menu titles and forms.

    ``str()`` (so a model's own ``__str__()`` decides what identifies it) with
    runs of whitespace collapsed to single spaces and over-long text truncated
    to ``limit`` characters with an ellipsis.
    """
    text = ' '.join(str(instance).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def is_nullable(tp: type | None) -> bool:
    """Whether ``None`` is an allowed value for the given type annotation."""
    if tp is None:
        return True
    if get_origin(tp) is Mapped:
        # defensively unwrap Mapped[...]; sqlmodel fields usually carry the bare type
        args = get_args(tp)
        if len(args) == 1:
            tp = args[0]
    origin = get_origin(tp)
    if origin is Union or origin is types.UnionType:
        return type(None) in get_args(tp)
    return tp is type(None)


@dataclass(frozen=True)
class FieldConstraints:
    min_length: int | None = None
    max_length: int | None = None
    max_digits: int | None = None
    decimal_places: int | None = None
    gt: Any = None
    ge: Any = None
    lt: Any = None
    le: Any = None
    multiple_of: Any = None

    def check(self, value: Any) -> str | None:
        """Return a human-readable error if ``value`` violates a constraint.

        Returns ``None`` when the value satisfies every constraint (or when no
        constraints are set). ``None`` values are always accepted here;
        nullability is checked separately by :attr:`TuiFieldInfo.is_valid`.
        """
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, str):
            return self._check_length(len(value), 'characters')
        if isinstance(value, Mapping):
            entries = list(value.values())
            if entries and all(isinstance(v, str) for v in entries):
                # text-like mapping (e.g. MultiLangStr): the length constraints
                # apply to each entry's text, not to the number of entries
                for text in entries:
                    error = self._check_length(len(text), 'characters')
                    if error is not None:
                        return error
                return None
            return self._check_length(len(value), 'items')
        if isinstance(value, (int, float, Decimal)):
            return self._check_number(value)
        if isinstance(value, (date, time)):  # datetime is a subclass of date
            return self._check_bounds(value)
        return None

    def _check_length(self, length: int, unit: str) -> str | None:
        if self.min_length is not None and length < self.min_length:
            return f'Must be at least {self.min_length} {unit}'
        if self.max_length is not None and length > self.max_length:
            return f'Must be at most {self.max_length} {unit}'
        return None

    def _check_number(self, value: float | Decimal) -> str | None:
        error = self._check_bounds(value)
        if error is not None:
            return error
        if self.multiple_of is not None:
            try:
                # decimal arithmetic keeps checks like 0.3 % 0.1 exact
                if Decimal(str(value)) % Decimal(str(self.multiple_of)) != 0:
                    return f'Must be a multiple of {self.multiple_of}'
            except InvalidOperation:
                pass
        if self.max_digits is not None or self.decimal_places is not None:
            try:
                digits = Decimal(str(value)).as_tuple()
            except InvalidOperation:
                return None
            total = len(digits.digits)
            fraction = -digits.exponent if digits.exponent < 0 else 0
            if self.max_digits is not None and total > self.max_digits:
                return f'Must have at most {self.max_digits} digits'
            if self.decimal_places is not None and fraction > self.decimal_places:
                return f'Must have at most {self.decimal_places} decimal places'
        return None

    def _check_bounds(self, value: Any) -> str | None:
        """Compare ``value`` against gt/ge/lt/le; skip incommensurable bounds."""
        for op, bound, message in (
            (operator.gt, self.gt, f'Must be greater than {self.gt}'),
            (operator.ge, self.ge, f'Must be at least {self.ge}'),
            (operator.lt, self.lt, f'Must be less than {self.lt}'),
            (operator.le, self.le, f'Must be at most {self.le}'),
        ):
            if bound is None:
                continue
            try:
                satisfied = op(value, bound)
            except TypeError:
                # value and bound are not comparable (e.g. datetime vs date);
                # this constraint cannot be checked, so skip it
                continue
            if not satisfied:
                return message
        return None


def get_field_constraints(field_info: FieldInfo) -> FieldConstraints:
    values: dict[str, Any] = {
        "min_length": None,
        "max_length": None,
        "max_digits": None,
        "decimal_places": None,
        "gt": None,
        "ge": None,
        "lt": None,
        "le": None,
        "multiple_of": None,
    }

    for meta in field_info.metadata:
        for attr in values:
            val = getattr(meta, attr, None)
            if val is not None:
                values[attr] = val

    return FieldConstraints(**values)


def _get_default_value(field: FieldInfo) -> Any:
    """Initial value for a field built without an instance: the ``default``
    from ``Field()``, the value produced by ``default_factory``, or ``None``.

    Mutable defaults are copied so later mutations (a widget editing the value,
    or a nested relationship form reusing the same field) cannot alias the
    shared default.
    """
    if field.default_factory is not None:
        value = field.default_factory()
    elif field.default is not PydanticUndefined:
        value = field.default
    else:
        return None
    if isinstance(value, (list, MutableMapping)):
        value = copy.copy(value)
    return value


@dataclass
class TuiFieldInfo:
    name: str
    title: str | None
    full_name: str
    field_type: type
    relationship_type: RelationshipType
    current_value: Any
    constraints: FieldConstraints
    back_populates: str | None = None
    default: Any = None
    default_factory: Callable[[], Any] | None = None

    def get_title(self) -> str:
        return self.title or self.name

    @property
    def is_valid(self) -> bool:
        """Whether the current value is acceptable for this field.

        A field is invalid when its value is ``None`` and the field's type does
        not allow ``None``, or when the value violates one of the field's
        constraints (see :meth:`FieldConstraints.check`). Relationship fields
        are always valid: their value starts as ``None`` and is only filled in
        when the user edits the relationship.
        """
        if self.relationship_type != RelationshipType.NONE:
            return True
        if self.current_value is None:
            return is_nullable(self.field_type)
        return self.constraints.check(self.current_value) is None


def get_class_fields(
        cls_or_instance: type[SQLModel] | SQLModel,
        name_prefix: str = '',
        exclude: set[str] | None = None,
) -> dict[str, TuiFieldInfo]:
    if isinstance(cls_or_instance, SQLModel):
        instance: SQLModel | None = cls_or_instance
        cls = type(instance)
    else:
        instance = None
        cls = cls_or_instance

    fields = {}
    exclude = exclude or set()
    for name, field in cls.model_fields.items():
        if _is_primary_key(field):
            continue
        if name in exclude:
            continue
        if getattr(field, "foreign_key", PydanticUndefined) not in (None, PydanticUndefined):
            continue

        fn = f'{name_prefix}.{name}' if name_prefix else name
        field_type = field.annotation
        if field_type is None:
            raise TypeError(f'Field {fn} has no type annotation')

        fields[name] = TuiFieldInfo(
            name=name,
            full_name=fn,
            field_type=field_type,
            relationship_type=RelationshipType.NONE,
            current_value=getattr(instance, name) if instance is not None else _get_default_value(field),
            title=field.title,
            default=field.default,
            default_factory=field.default_factory,
            constraints=get_field_constraints(field),
        )

    mapper = inspect(cls, raiseerr=False)
    if mapper is not None:
        # plain (non-table) SQLModel classes have no mapper and no relationships
        for name, rel_prop in mapper.relationships.items():
            if name in exclude:
                continue
            fn = f'{name_prefix}.{name}' if name_prefix else name
            title = rel_prop.info.get("title", name)
            if not isinstance(title, str):
                title = None

            fields[name] = TuiFieldInfo(
                name=name,
                full_name=fn,
                field_type=rel_prop.mapper.class_,
                relationship_type=RelationshipType.MANY if rel_prop.uselist else RelationshipType.SINGLE,
                # MANY relationships start as an empty list (constructing the model
                # with None would fail); SINGLE stays None until edited
                current_value=getattr(instance, name) if instance is not None else ([] if rel_prop.uselist else None),
                title=title,
                back_populates=rel_prop.back_populates,
                constraints=FieldConstraints(),
            )
    return fields


def _is_primary_key(field_info: FieldInfo) -> bool:
    return getattr(field_info, "primary_key", False) is True
