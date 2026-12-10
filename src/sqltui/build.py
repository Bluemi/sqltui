
from .widget_builder.selector import WidgetSelector
from .model import TuiModel, get_class_fields
from .tui import FieldInputApp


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
