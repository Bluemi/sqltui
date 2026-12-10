
from .model import TuiModel, get_class_fields
from .tui import FieldInputApp
from .widget_builder.selector import WidgetSelector


def build[T: TuiModel](
        cls_or_instance: type[T] | T,
        selector: WidgetSelector | None = None,
) -> T:
    selector = selector or WidgetSelector.default()

    field_infos = get_class_fields(cls_or_instance, '')

    app = FieldInputApp(field_infos, selector)
    app.run(headless=False)

    if isinstance(cls_or_instance, TuiModel):
        for name, field_info in field_infos.items():
            setattr(cls_or_instance, name, field_info.current_value)
    elif isinstance(cls_or_instance, type):
        data = {name: field_info.current_value for name, field_info in field_infos.items()}
        cls_or_instance = cls_or_instance(**data)

    return cls_or_instance
