from collections.abc import Sequence

from sqltui.widget_builder.base_widget_builder import WidgetBuilder
from sqltui.widget_builder.booleans import BoolInput
from sqltui.widget_builder.dates import (
    DateInput,
    DateTimeInput,
    TimeInput,
)
from sqltui.widget_builder.multi_lang_str import MultiLangText
from sqltui.widget_builder.numbers import NumberInput
from sqltui.widget_builder.relationship import (
    RelationshipMany,
    RelationshipSingle,
)
from sqltui.widget_builder.text import TextInput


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
                TextInput(), MultiLangText(languages), DateTimeInput(), DateInput(),
                TimeInput(), NumberInput(), BoolInput(), RelationshipMany(),
                RelationshipSingle()
            ],
            []
        )
