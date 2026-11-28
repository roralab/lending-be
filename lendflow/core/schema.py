"""The base model every API request and response DTO inherits.

JSON on the wire is camelCase to match the original Java services and the frontend contract
(`apps/*/src/api/types.ts`), while Python code keeps snake_case fields. Requests may arrive with
either spelling (``populate_by_name``); responses are always serialized by alias, which FastAPI
does by default for ``response_model``.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )
