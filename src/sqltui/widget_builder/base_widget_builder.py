import types
from typing import Union, get_args, get_origin, TYPE_CHECKING
from abc import ABC, abstractmethod
from collections.abc import Callable, Container

from textual.message import Message
from textual.widget import Widget

if TYPE_CHECKING:
    from .selector import WidgetSelector
    from ..model import TuiFieldInfo


class FieldLoadDone(Message):
    """Emitted whenever any field widget is done loading."""
    def __init__(self, field_info: TuiFieldInfo) -> None:
        self.field_info = field_info
        super().__init__()


class FieldValueChanged(Message):
    """Emitted whenever a field widget silently mutates ``field_info.current_value``.

    Unlike ``FieldLoadDone``, this does not cause the field's display widget to
    recompose, so it is safe to post from high-frequency change handlers.
    """
    def __init__(self, field_info: TuiFieldInfo) -> None:
        self.field_info = field_info
        super().__init__()


def split_types(tp: type) -> set[type]:
    origin = get_origin(tp)

    if origin is Union or origin is types.UnionType:
        args = set(get_args(tp))
    else:
        args = {tp}

    return args


class WidgetBuilder(ABC):
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    def can_load(self, field_info: TuiFieldInfo) -> bool:
        ...

    # noinspection method-may-be-static
    def can_load_type(self, field_info: TuiFieldInfo, produce_types: type | set[type], strict: bool = False) -> bool:
        if not isinstance(produce_types, set):
            produce_types = {produce_types}
        field_types = split_types(field_info.field_type)
        # if strict, all types, that can be produced, must be accepted by field
        if strict:
            return produce_types.issubset(field_types)
        # if not strict, it is enough if the widget can load something, that is not None and can be accepted by field
        res = bool((produce_types & field_types) - {type(None)})
        return res

    def for_field(self, field_name: str | Container[str]) -> WidgetBuilder:
        if isinstance(field_name, str):
            field_name = {field_name}
        return _ConjoinedWidgetBuilder(self, lambda f: f.full_name in field_name)

    @abstractmethod
    def build_widget(self, field_info: TuiFieldInfo, selector: 'WidgetSelector') -> Widget:
        ...


class _ConjoinedWidgetBuilder(WidgetBuilder):
    def __init__(self, wrapped: WidgetBuilder, can_load: Callable[[TuiFieldInfo], bool]):
        self.wrapped = wrapped
        self._can_load = can_load

    def name(self) -> str:
        return self.wrapped.name()

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.wrapped.can_load(field_info) and self._can_load(field_info)

    def build_widget(self, field_info: TuiFieldInfo, selector: 'WidgetSelector') -> Widget:
        return self.wrapped.build_widget(field_info, selector)


class CustomWidgetBuilder(WidgetBuilder):
    def __init__(
            self,
            name: str,
            matcher: Callable[[TuiFieldInfo], bool],
            build_func: Callable[[TuiFieldInfo], Widget]
    ):
        super().__init__()
        self._name = name
        self.matcher = matcher
        self.build_func = build_func

    def name(self) -> str:
        return self._name

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.matcher(field_info)

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return self.build_func(field_info)
