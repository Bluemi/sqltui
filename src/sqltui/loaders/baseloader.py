from abc import ABC, abstractmethod
from typing import Protocol

from ..model import TuiFieldInfo


class FieldLoader[T](Protocol):
    def __call__(self, field_info: TuiFieldInfo | None) -> T:
        pass


class BaseMatchingFieldLoader[T](ABC):
    @abstractmethod
    def can_load(self, field_info: TuiFieldInfo) -> bool:
        ...

    @abstractmethod
    def load(self, field_info: TuiFieldInfo) -> T:
        ...
