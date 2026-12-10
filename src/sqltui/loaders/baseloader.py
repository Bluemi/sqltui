from abc import ABC, abstractmethod

from textual.widget import Widget

from ..model import TuiFieldInfo


class FieldLoader[T](ABC):
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    def build_input_widget(self, field_info: TuiFieldInfo) -> Widget:
        ...

    @abstractmethod
    def can_load(self, field_info: TuiFieldInfo) -> bool:
        ...
