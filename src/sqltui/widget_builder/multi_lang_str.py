from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from pydantic_core import core_schema
from sqlalchemy.ext.mutable import MutableDict
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widget import Widget
from textual.widgets import Label, TextArea

from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import (
    FieldValueChanged,
    InputBorderMixin,
    WidgetBuilder,
)

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector

# languages seeded into an empty MultiLangStr field and rendered as text areas;
# pass ``languages`` to MultiLangTextBuilder/MultiLangTextWidget to override
DEFAULT_LANGUAGES: tuple[str, ...] = ('en', 'de-informal')


class MultiLangStr(MutableDict):
    @classmethod
    def __get_pydantic_core_schema__(cls, _source_type: Any, handler: Any):
        return core_schema.no_info_after_validator_function(
            cls, handler(dict[str, str])
        )


class MultiLangTextWidget(InputBorderMixin, Horizontal):
    DEFAULT_CSS = """
        MultiLangTextWidget {
            height: auto;
        }

        /* Vertical defaults to height 1fr, which would add a stray blank line
           above each language's text area */
        MultiLangTextWidget Vertical {
            height: auto;
        }

        MultiLangTextWidget TextArea {
            height: auto;
            min-height: 3;
            max-height: 5;
            width: 1fr;  /* Share horizontal space evenly between languages */
        }
        """

    def __init__(
            self,
            field_info: TuiFieldInfo,
            languages: Sequence[str] | None = None,
            **kwargs,
    ):
        super().__init__(**kwargs)
        self.field_info = field_info
        self.languages = tuple(languages) if languages is not None else DEFAULT_LANGUAGES
        self._init_border()

    def _normalize_value(self):
        if self.field_info.current_value is None:
            self.field_info.current_value = MultiLangStr(
                {lang: '' for lang in self.languages}
            )

    def compose(self) -> ComposeResult:
        self._normalize_value()
        value = self.field_info.current_value
        # render the configured languages (in order) plus any languages already
        # present in the value, so existing entries are neither hidden nor lost
        langs = list(self.languages)
        langs += [lang for lang in value if lang not in self.languages]
        for lang in langs:
            with Vertical():
                yield Label(lang)
                yield TextArea(value.get(lang, ''), placeholder=lang, id=f'text_input_{lang}', name=lang)

    @on(TextArea.Changed)
    def handle_text_change(self, event: TextArea.Changed) -> None:
        lang = event.text_area.name  # or event.text_area.id
        text = event.text_area.text
        # hard-limit each language to max_length; assigning re-emits Changed,
        # which is a no-op here since the truncated text already fits
        max_length = self.field_info.constraints.max_length
        if max_length is not None and len(text) > max_length:
            text = text[:max_length]
            event.text_area.text = text
        self.field_info.current_value[lang] = text
        self._refresh_border()
        self.post_message(FieldValueChanged(self.field_info))


class MultiLangTextBuilder(WidgetBuilder):
    def __init__(self, languages: Sequence[str] | None = None):
        super().__init__()
        self.languages = tuple(languages) if languages is not None else DEFAULT_LANGUAGES

    def name(self) -> str:
        return 'Edit'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return MultiLangTextWidget(field_info, languages=self.languages)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, MultiLangStr)
