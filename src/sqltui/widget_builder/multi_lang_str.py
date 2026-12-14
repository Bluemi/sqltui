from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic_core import core_schema
from sqlalchemy.ext.mutable import MutableDict
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.widget import Widget
from textual.widgets import Button, Label, RadioButton, RadioSet, TextArea

from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import (
    FieldLoadDone,
    FieldValueChanged,
    InputBorderMixin,
    VimRadioSet,
    WidgetBuilder,
)

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector

# languages seeded into an empty MultiLangStr field and rendered as text areas;
# pass ``languages`` to MultiLangText/MultiLangTextWidget to override
DEFAULT_LANGUAGES: tuple[str, ...] = ('en', 'de-informal')

# file extensions that count as language texts when loading from a directory;
# pass ``suffixes`` to LoadFromDir/LoadFromDirWidget to override
DEFAULT_TEXT_SUFFIXES: frozenset[str] = frozenset({'.txt', '.md', '.markdown', '.rst'})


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


class MultiLangText(WidgetBuilder):
    def __init__(self, languages: Sequence[str] | None = None):
        super().__init__()
        self.languages = tuple(languages) if languages is not None else DEFAULT_LANGUAGES

    def name(self) -> str:
        return 'Edit'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return MultiLangTextWidget(field_info, languages=self.languages)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, MultiLangStr)


def _normalize_suffixes(suffixes: Iterable[str]) -> frozenset[str]:
    """Normalize suffix spellings: 'txt', '.txt' and '.TXT' all mean '.txt'."""
    return frozenset('.' + suffix.lstrip('.').lower() for suffix in suffixes)


def _text_files(directory: Path, suffixes: frozenset[str]) -> list[Path]:
    """The regular files of ``directory`` whose extension is in ``suffixes``,
    sorted by name."""
    return sorted(
        (path for path in directory.iterdir()
         if path.is_file() and path.suffix.lower() in suffixes),
        key=lambda path: path.name,
    )


class LoadFromDirWidget(Vertical):
    """Picker over the sub-directories of a root directory.

    One radio button per sub-directory, navigable with vim-style ``j``/``k``
    (see :class:`~sqltui.widget_builder.base_widget_builder.VimRadioSet`);
    picking one loads
    its text files into the field as a MultiLangStr (file name without
    extension is the language key, file content the value) and closes the
    picker. Cancelling closes it with the field's value unchanged.
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('escape', 'cancel', 'Cancel'),
    ]

    DEFAULT_CSS = """
        LoadFromDirWidget {
            height: auto;
            border-left: solid $primary;
            padding-left: 2;
        }
        /* one line, so a long path can't push the pick list down (see
           PickFromDbWidget.DEFAULT_CSS) */
        LoadFromDirWidget Label.pick-title {
            text-style: bold;
            text-wrap: nowrap;
            text-overflow: ellipsis;
            margin-bottom: 1;
        }
        LoadFromDirWidget RadioSet {
            height: auto;
            max-height: 12;
        }
        """

    def __init__(
            self,
            field_info: TuiFieldInfo,
            root_dir: str | Path,
            suffixes: frozenset[str] = DEFAULT_TEXT_SUFFIXES,
            **kwargs,
    ):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._root = Path(root_dir)
        self._suffixes = suffixes
        try:
            self._dirs = sorted(
                (path for path in self._root.iterdir() if path.is_dir()),
                key=lambda path: path.name,
            )
        except OSError:
            # a missing root (or a path that isn't a directory) just leaves
            # nothing to pick; on_mount warns and closes the picker
            self._dirs = []

    def on_mount(self) -> None:
        if not self._dirs:
            self.notify(f'No sub-directories found in {self._root}', severity='warning')
            self.post_message(FieldLoadDone(self.field_info))
            return
        self.query_one(VimRadioSet).focus()

    def _current(self) -> str:
        """What the field holds so far, for the heading: the languages with
        non-empty text, or 'no value yet'."""
        current = self.field_info.current_value
        langs = [lang for lang, text in (current or {}).items() if text]
        return f'currently: {", ".join(langs)}' if langs else 'no value yet'

    def _heading(self) -> str:
        count = (
            f'{len(self._dirs)} sub-directory'
            if len(self._dirs) == 1
            else f'{len(self._dirs)} sub-directories'
        )
        return f'Load from {self._root} ({count}) — {self._current()}'

    def compose(self) -> ComposeResult:
        yield Label(self._heading(), classes='pick-title')
        yield VimRadioSet(
            *[RadioButton(directory.name) for directory in self._dirs],
            id='dir_radio',
        )
        yield Button('Cancel', id='cancel_btn')

    def action_cancel(self) -> None:
        self.post_message(FieldLoadDone(self.field_info))

    @on(RadioSet.Changed, '#dir_radio')
    def handle_selected(self, event: RadioSet.Changed) -> None:
        directory = self._dirs[event.radio_set.pressed_index]
        try:
            paths = _text_files(directory, self._suffixes)
        except OSError as e:
            self.notify(f'Cannot read {directory.name}: {e}', severity='error')
            return
        value = MultiLangStr()
        unreadable: list[str] = []
        for path in paths:
            try:
                text = path.read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError):
                unreadable.append(path.name)
                continue
            # a file's trailing newline (or whitespace) isn't part of its text
            value[path.stem] = text.rstrip()
        if not value:
            # nothing loaded: warn and keep the picker open, so another
            # sub-directory can be picked instead
            if unreadable:
                self.notify(f'Could not read any text file in {directory.name}', severity='error')
            else:
                self.notify(f'No text files in {directory.name}', severity='warning')
            return
        # the loaded mapping replaces whatever the field held
        self.field_info.current_value = value
        if unreadable:
            self.notify(f'Skipped unreadable files: {", ".join(unreadable)}', severity='warning')
        self.post_message(FieldLoadDone(self.field_info))

    @on(Button.Pressed, '#cancel_btn')
    def handle_cancel(self, _event: Button.Pressed) -> None:
        self.action_cancel()


class LoadFromDir(WidgetBuilder):
    """Field loader that reads a MultiLangStr from a directory of text files.

    Register with ``selector.with_loader(LoadFromDir(root_dir))``; it is not
    part of ``WidgetSelector.default()``. ``root_dir`` holds one sub-directory
    per text to load; the picker offers them as radio buttons (vim ``j``/``k``
    to navigate), and picking one loads every text file inside it (by default
    only ``DEFAULT_TEXT_SUFFIXES`` extensions count, override with
    ``suffixes``): the file name without extension is
    the language key (``en.txt`` → ``en``), the file content — trailing
    whitespace stripped — the value. The loaded mapping replaces the field's
    current value. Unreadable files are skipped with a warning; a
    sub-directory without matching files keeps the picker open. Narrow it
    further with ``for_field()``.
    """

    def __init__(self, root_dir: str | Path, suffixes: Iterable[str] | None = None):
        super().__init__()
        self.root_dir = Path(root_dir)
        self.suffixes = _normalize_suffixes(suffixes) if suffixes is not None else DEFAULT_TEXT_SUFFIXES

    def name(self) -> str:
        return 'Load from Dir'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return LoadFromDirWidget(field_info, self.root_dir, self.suffixes)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, MultiLangStr)
