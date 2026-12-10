from typing import Any

from pydantic_core import core_schema
from sqlalchemy.ext.mutable import MutableDict


class MultiLangStr(MutableDict):
    @classmethod
    def __get_pydantic_core_schema__(cls, _source_type: Any, handler: Any):
        return core_schema.no_info_after_validator_function(
            cls, handler(dict[str, str])
        )
