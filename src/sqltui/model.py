from dataclasses import dataclass
from enum import Enum
from typing import Any

from pydantic_core import PydanticUndefined
from sqlalchemy import inspect
from sqlmodel import SQLModel
from sqlmodel.main import FieldInfo


class RelationshipType(Enum):
    NONE = 0
    SINGLE = 1
    MANY = 2


@dataclass
class TuiFieldInfo:
    name: str
    title: str | None
    full_name: str
    field_type: type
    relationship_type: RelationshipType
    current_value: Any
    back_populates: str | None = None

    def get_title(self) -> str:
        return self.title or self.name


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
        )
    return fields


def _is_primary_key(field_info: FieldInfo) -> bool:
    return getattr(field_info, "primary_key", False) is True
