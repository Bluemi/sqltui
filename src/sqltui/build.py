
from .model import TuiModel, get_class_fields
from .tui import FieldInputApp
from .widget_builder.selector import WidgetSelector


class _BuildMeta:
    def __init__(self):
        self.parent_field_name = ''


def build[T: TuiModel](
        cls_or_instance: type[T] | T,
        loaders: WidgetSelector | None = None,
        _meta: _BuildMeta | None = None
) -> T:
    _meta = _meta or _BuildMeta()

    loaders = loaders or WidgetSelector.default()

    field_infos = get_class_fields(cls_or_instance, _meta.parent_field_name)

    app = FieldInputApp(field_infos, loaders)
    app.run(headless=False)

    if isinstance(cls_or_instance, TuiModel):
        for name, field_info in field_infos.items():
            setattr(cls_or_instance, name, field_info.current_value)
    elif isinstance(cls_or_instance, type):
        data = {name: field_info.current_value for name, field_info in field_infos.items()}
        cls_or_instance = cls_or_instance(**data)

    return cls_or_instance
