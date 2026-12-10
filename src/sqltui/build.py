from typing import List

from .loaders.baseloader import FieldLoader
from .loaders.text import SimpleTextLoader
from .model import TuiModel, get_class_fields
from .tui import FieldInputApp


class _BuildMeta:
    def __init__(self):
        self.parent_field_name = ''


def build_default_loaders() -> List[FieldLoader]:
    return [
        SimpleTextLoader(),
    ]


def build[T: TuiModel](
        cls_or_instance: type[T] | T,
        loaders: List[FieldLoader] | None = None,
        _meta: _BuildMeta | None = None
) -> T:
    _meta = _meta or _BuildMeta()

    loaders = loaders or build_default_loaders()

    field_infos = get_class_fields(cls_or_instance, _meta.parent_field_name)

    app = FieldInputApp(field_infos, loaders)
    app.run(headless=False)
