from sqlmodel import SQLModel

from .model import get_class_fields
from .tui import FieldInputApp
from .widget_builder.selector import WidgetSelector


def build[T: SQLModel](
        cls_or_instance: type[T] | T,
        selector: WidgetSelector | None = None,
) -> T | None:
    selector = selector or WidgetSelector.default()

    field_infos = get_class_fields(cls_or_instance, '')

    app = FieldInputApp(field_infos, selector)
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
