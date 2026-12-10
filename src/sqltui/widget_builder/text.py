from collections.abc import Iterable
from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import DirectoryTree, Input

from sqltui.model import TuiFieldInfo
from sqltui.widget_builder.base_widget_builder import WidgetBuilder, FieldLoadDone


class SimpleTextWidget(Horizontal):
    def __init__(self, field_info: TuiFieldInfo, **kwargs):
        super().__init__(**kwargs)
        self.field_info = field_info

    def compose(self) -> ComposeResult:
        yield Input(self.field_info.current_value or '', placeholder=self.field_info.name, id='text_input')

    @on(Input.Changed, "#text_input")
    def handle_name_change(self, event: Input.Changed) -> None:
        self.field_info.current_value = event.value


class SimpleTextBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'Edit'

    def build_input_widget(self, field_info: TuiFieldInfo) -> Widget:
        return SimpleTextWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return field_info.field_type == str


class FilteredDirectoryTree(DirectoryTree):
    BINDINGS = [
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
    DEFAULT_CSS = """
    FileTextWidget {
        height: 7;
    }

    FileTextWidget FilteredDirectoryTree {
        height: 100%;
        width: 1fr;
    }
    """

    def __init__(self, field_info: TuiFieldInfo, root_path: str | Path = ".", **kwargs) -> None:
        super().__init__(**kwargs)
        self.field_info = field_info
        self.root_path = root_path

    def compose(self) -> ComposeResult:
        yield FilteredDirectoryTree(self.root_path, id="file_tree")

    @on(DirectoryTree.FileSelected, "#file_tree")
    def handle_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        try:
            self.field_info.current_value = event.path.read_text(encoding="utf-8")
            self.post_message(FieldLoadDone(self.field_info))
        except (OSError, UnicodeDecodeError) as e:
            self.notify(f"Failed to read file: {e}", severity="error")


class LoadTextFromFileBuilder(WidgetBuilder):
    def name(self) -> str:
        return 'Load File'

    def build_input_widget(self, field_info: TuiFieldInfo) -> Widget:
        return LoadTextFromFileWidget(field_info)

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return field_info.field_type == str
