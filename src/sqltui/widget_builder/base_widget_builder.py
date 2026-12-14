import types
from abc import ABC, abstractmethod
from collections.abc import Callable, Container
from typing import TYPE_CHECKING, ClassVar, Union, get_args, get_origin

from textual.binding import Binding, BindingType
from textual.events import DescendantFocus
from textual.message import Message
from textual.widget import Widget
from textual.widgets import RadioSet

from ..model import TuiFieldInfo

if TYPE_CHECKING:
    from .selector import WidgetSelector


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


class InputBorderMixin:
    """Three-state border feedback for a field's input widget.

    The host widget carries one of three CSS classes (styled in
    ``FieldsInputWidget.DEFAULT_CSS``):

    - ``field-untouched``: the field has not been interacted with yet (blue)
    - ``field-valid``: the field holds a valid value (green)
    - ``field-invalid``: the field holds an invalid value (red)

    A field counts as touched once it is created with a non-``None`` value or
    once its input receives focus. Hosts must call :meth:`_init_border` from
    ``__init__`` (after ``field_info`` is set) and :meth:`_refresh_border`
    whenever ``field_info.current_value`` or the input's validity changes.
    """

    field_info: TuiFieldInfo

    _touched: bool = False

    def _init_border(self) -> None:
        """Initialize the border state; call from ``__init__``."""
        self._touched = self.field_info.current_value is not None
        self._refresh_border()

    def on_descendant_focus(self, _event: DescendantFocus) -> None:
        """Mark the field as touched when one of its inputs gets focus.

        Named after Textual's naming-convention dispatch, because ``@on``
        handlers are only collected on classes that use the message-pump
        metaclass, not on plain mixins.
        """
        if not self._touched:
            self._touched = True
            self._refresh_border()

    def _is_input_valid(self) -> bool:
        """Whether the input currently holds a valid value.

        Hosts may override this to account for widget-local errors (e.g. a
        number that fails to parse).
        """
        return self.field_info.is_valid

    def _has_input_error(self) -> bool:
        """Whether the input currently signals a widget-local error.

        Hosts may override this (e.g. a number that fails to parse or a date
        that does not match the template). A local error implies the field
        has been interacted with, even if no value was stored.
        """
        return False

    def _refresh_border(self) -> None:
        """Recompute the border state class; call after value changes."""
        if self.field_info.current_value is not None or self._has_input_error():
            # a field that holds a value (or shows a local error) has been
            # interacted with, even if that happened programmatically
            self._touched = True
        if not self._touched:
            state = 'untouched'
        elif self._is_input_valid():
            state = 'valid'
        else:
            state = 'invalid'
        self.add_class('field-border')
        for name in ('untouched', 'valid', 'invalid'):
            self.set_class(name == state, f'field-{name}')


class VimRadioSet(RadioSet):
    """A :class:`RadioSet` with vim-style ``j``/``k`` bindings on top of the
    arrow keys and ``enter``/``space`` to press the highlighted button."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('j', 'next_button', 'Next', show=False),
        Binding('k', 'previous_button', 'Previous', show=False),
    ]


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
        return _FieldScoped(self, lambda f: f.full_name in field_name)

    @abstractmethod
    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        ...


class _FieldScoped(WidgetBuilder):
    def __init__(self, wrapped: WidgetBuilder, can_load: Callable[[TuiFieldInfo], bool]):
        self.wrapped = wrapped
        self._can_load = can_load

    def name(self) -> str:
        return self.wrapped.name()

    def can_load(self, field_info: TuiFieldInfo) -> bool:
        return self.wrapped.can_load(field_info) and self._can_load(field_info)

    def build_widget(self, field_info: TuiFieldInfo, selector: WidgetSelector) -> Widget:
        return self.wrapped.build_widget(field_info, selector)


class CustomWidget(WidgetBuilder):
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
