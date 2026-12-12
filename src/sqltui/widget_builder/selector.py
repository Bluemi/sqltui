from collections.abc import Sequence

from sqltui.widget_builder.base_widget_builder import WidgetBuilder
from sqltui.widget_builder.booleans import SimpleBoolBuilder
from sqltui.widget_builder.dates import (
    SimpleDateBuilder,
    SimpleDateTimeBuilder,
    SimpleTimeBuilder,
)
from sqltui.widget_builder.multi_lang_str import MultiLangTextBuilder
from sqltui.widget_builder.numbers import SimpleNumberBuilder
from sqltui.widget_builder.relationship import (
    RelationshipManyBuilder,
    RelationshipSingleBuilder,
)
from sqltui.widget_builder.text import SimpleTextBuilder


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
    def default(languages: Sequence[str] | None = None):
        return WidgetSelector(
            [
                SimpleTextBuilder(), MultiLangTextBuilder(languages), SimpleDateTimeBuilder(), SimpleDateBuilder(),
                SimpleTimeBuilder(), SimpleNumberBuilder(), SimpleBoolBuilder(), RelationshipManyBuilder(),
                RelationshipSingleBuilder()
            ],
            []
        )
