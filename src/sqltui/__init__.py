from .main_menu import main_menu
from .tui import build
from .widget_builder.dates import format_datetime, weekly
from .widget_builder.multi_lang_str import MultiLangStr

__all__ = ['MultiLangStr', 'build', 'format_datetime', 'main', 'main_menu', 'weekly']


def main() -> None:
    """Entry point of the ``sqltui`` console script; runs the interactive demo.

    :mod:`sqltui.demo` is imported lazily so that importing the package does
    not pull in the demo models.
    """
    from .demo import main as _demo_main

    _demo_main()
