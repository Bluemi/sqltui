import types
from dataclasses import dataclass
from enum import Enum
from typing import Any, Union, get_args, get_origin, Callable

from pydantic_core import PydanticUndefined
from sqlalchemy import inspect
from sqlalchemy.orm import Mapped
from sqlmodel import SQLModel
from sqlmodel.main import FieldInfo


class RelationshipType(Enum):
    NONE = 0
    SINGLE = 1
    MANY = 2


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


@dataclass
class TuiFieldInfo:
    name: str
    title: str | None
    full_name: str
    field_type: type
    relationship_type: RelationshipType
    current_value: Any
    constrains: FieldConstraints
    back_populates: str | None = None
    default: Any = None
    default_factory: Callable[[], Any] | None = None

    def get_title(self) -> str:
        return self.title or self.name

    @property
    def is_valid(self) -> bool:
        """Whether the current value is acceptable for this field.

        A field is invalid only when its value is ``None`` and the field's
        type does not allow ``None``. Relationship fields are always valid:
        their value starts as ``None`` and is only filled in when the user
        edits the relationship.
        """
        if self.relationship_type != RelationshipType.NONE:
            return True
        return self.current_value is not None or is_nullable(self.field_type)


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
            current_value=getattr(instance, name) if instance is not None else None,
            title=field.title,
            default=field.default,
            default_factory=field.default_factory,
            constrains=get_field_constraints(field),
        )

    for name, rel_prop in inspect(cls).relationships.items():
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
            current_value=getattr(instance, name) if instance is not None else None,
            title=title,
            back_populates=rel_prop.back_populates,
            constrains=FieldConstraints(),
        )
    return fields


def _is_primary_key(field_info: FieldInfo) -> bool:
    return getattr(field_info, "primary_key", False) is True
