from collections.abc import Callable

from textual.widget import Widget

from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import CustomWidgetBuilder, WidgetBuilder
from sqltui.widget_builder.booleans import SimpleBoolBuilder
from sqltui.widget_builder.dates import SimpleDateBuilder
from sqltui.widget_builder.multi_lang_str import MultiLangTextBuilder
from sqltui.widget_builder.numbers import SimpleNumberBuilder
from sqltui.widget_builder.relationship import RelationshipManyBuilder, RelationshipSingleBuilder
from sqltui.widget_builder.text import LoadTextFromFileBuilder, SimpleTextBuilder


class WidgetSelector:
    def __init__(self, displayer: list[WidgetBuilder], field_loader: list[WidgetBuilder]):
        self.displayer = displayer
        self.field_loader = field_loader

    def with_displayer(
            self,
            builder: WidgetBuilder,
            append: bool = True,
    ) -> WidgetSelector:
        if append:
            self.displayer.append(builder)
        else:
            self.displayer.insert(0, builder)
        return self

    def with_loader(
            self,
            builder: WidgetBuilder,
            append: bool = True,
    ) -> WidgetSelector:
        if append:
            self.field_loader.append(builder)
        else:
            self.field_loader.insert(0, builder)
        return self

    @staticmethod
    def default():
        return WidgetSelector(
            [
                SimpleTextBuilder(), MultiLangTextBuilder(), SimpleDateBuilder(), SimpleNumberBuilder(),
                SimpleBoolBuilder(), RelationshipManyBuilder(), RelationshipSingleBuilder()
            ],
            [LoadTextFromFileBuilder()]
        )


def _add_widget_builder(
        widget_builder_list: list[WidgetBuilder],
        name: str,
        matcher: Callable[[TuiFieldInfo], bool],
        field_builder: Callable[[TuiFieldInfo], Widget],
        append: bool = True,
        for_field: str | None = None
):
    if for_field is not None:
        matcher = lambda field: matcher(field) and field.full_name == for_field
    builder = CustomWidgetBuilder(name, matcher, field_builder)
    if append:
        widget_builder_list.append(builder)
    else:
        widget_builder_list.insert(0, builder)
