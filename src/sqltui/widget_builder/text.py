from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Button, DirectoryTree, TextArea

from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import (
    FieldLoadDone,
    FieldValueChanged,
    InputBorderMixin,
    WidgetBuilder,
)

if TYPE_CHECKING:
    from sqltui.widget_builder.selector import WidgetSelector


class SimpleTextWidget(InputBorderMixin, Horizontal):
    DEFAULT_CSS = """
        MultiLangTextWidget {
            height: auto;
        }

        SimpleTextWidget TextArea {
            height: auto;
            min-height: 3;
            max-height: 5;
            width: 1fr;  /* Share horizontal space evenly between languages */
        }
        """

    def __init__(self, field_info: TuiFieldInfo, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info
        self._init_border()

    def _is_input_valid(self) -> bool:
        return self.field_info.is_valid
        # if not self.field_info.is_valid:
        #     return False
        # return self.allow_empty or bool(self.field_info.current_value)


    def compose(self) -> ComposeResult:
        yield TextArea(self.field_info.current_value or '', placeholder=self.field_info.name, id='text_input')

    @on(TextArea.Changed, "#text_input")
    def handle_name_change(self, event: TextArea.Changed) -> None:
        text = event.text_area.text
        # hard-limit the input to max_length; assigning below re-emits Changed,
        # which is a no-op here since the truncated text already fits
        max_length = self.field_info.constraints.max_length
        if max_length is not None and len(text) > max_length:
            text = text[:max_length]
            event.text_area.text = text
        self.field_info.current_value = text
        self._refresh_border()
        self.post_message(FieldValueChanged(self.field_info))


class SimpleTextBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'Edit'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return SimpleTextWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, str)


class FilteredDirectoryTree(DirectoryTree):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+h", "toggle_hidden", "Toggle hidden files"),
    ]

    def __init__(self, path: str | Path = ".", **kwargs) -> None:
        super().__init__(path, **kwargs)
        self.show_hidden = False

    def filter_paths(self, paths: Iterable[Path]) -> Iterable[Path]:
        if self.show_hidden:
            return paths
        return [p for p in paths if not p.name.startswith(".")]

    def action_toggle_hidden(self) -> None:
        self.show_hidden = not self.show_hidden
        self.reload()


class LoadTextFromFileWidget(Horizontal):
    BINDINGS: ClassVar[list[BindingType]] = [("escape", "cancel", "Cancel")]

    DEFAULT_CSS = """
        LoadTextFromFileWidget {
            height: auto;
        }

        LoadTextFromFileWidget FilteredDirectoryTree {
            height: auto;
            min-height: 5;
            max-height: 15;
            width: 1fr;
        }
        """

    def __init__(self, field_info: TuiFieldInfo, root_path: str | Path = ".", **kwargs) -> None:
        super().__init__(**kwargs)
        self.field_info = field_info
        self.root_path = root_path

    def compose(self) -> ComposeResult:
        yield FilteredDirectoryTree(self.root_path, id="file_tree")
        yield Button("Cancel", id="cancel_btn")

    def action_cancel(self) -> None:
        self.post_message(FieldLoadDone(self.field_info))

    @on(Button.Pressed, "#cancel_btn")
    def handle_cancel(self) -> None:
        self.action_cancel()

    @on(DirectoryTree.FileSelected, "#file_tree")
    def handle_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        try:
            text = event.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            self.notify(f"Failed to read file: {e}", severity="error")
            return
        error = self.field_info.constraints.check(text)
        if error is not None:
            self.notify(f"File content rejected: {error}", severity="error")
            return
        self.field_info.current_value = text
        self.post_message(FieldLoadDone(self.field_info))


class LoadTextFromFileBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'Load File'

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return LoadTextFromFileWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.can_load_type(field_info, str)
