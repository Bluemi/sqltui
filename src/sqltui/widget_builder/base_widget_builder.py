from abc import ABC, abstractmethod
from typing import Callable

from textual.widget import Widget

from ..model import TuiFieldInfo


class WidgetBuilder(ABC):
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    def can_load(self, field_info: TuiFieldInfo) -> bool:
        ...

    @abstractmethod
    def build_input_widget(self, field_info: TuiFieldInfo) -> Widget:
        ...


class CustomWidgetBuilder(WidgetBuilder):
    def __init__(
            self,
            name: str,
            matcher: Callable[[TuiFieldInfo], bool],
            build_func: Callable[[TuiFieldInfo], Widget]
    ):
        super().__init__()
        self.name = name
        self.matcher = matcher
        self.build_func = build_func

    def name(self) -> str:
        return self.name

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.matcher(field_info)

    def build_input_widget(self, field_info: TuiFieldInfo) -> Widget:
        return self.build_func(field_info)
