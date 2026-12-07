from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    PlainSerializer,
    SerializerFunctionWrapHandler,
    StringConstraints,
    ValidationError,
    model_serializer,
)
from pydantic.alias_generators import to_camel

NonEmpty = Annotated[str, StringConstraints(min_length=1)]
"""Text that may not be empty (zod: z.string().min(1))."""

Trimmed = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
"""Trimmed text that may not be empty (zod: z.string().trim().min(1))."""


def js_number(value: float) -> int | float:
    return int(value) if value.is_integer() else value


JsNumber = Annotated[float, PlainSerializer(js_number)]
"""A computed number written like JavaScript writes it: 1.0 as 1 (same JSON as the Node version)."""


class Model(BaseModel):
    """Base of every schema: camelCase in JSON (same as the Node version), snake_case in Python.

    - `field: X | None = None` is optional: left out of the output when None (zod `.optional()`).
    - `field: X | None` without a default is nullable: always in the output, maybe as null (zod `.nullable()`).
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
    )

    @model_serializer(mode="wrap")
    def _omit_absent_optionals(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for name, field in type(self).model_fields.items():
            if not field.is_required() and field.default is None and getattr(self, name) is None:
                data.pop(field.alias or name, None)
                data.pop(name, None)
        return data


VALUE_ERROR_PREFIX = "Value error, "
"""Pydantic's prefix for messages of our own validators; zod has none."""


def format_validation_error(error: ValidationError) -> str:
    """One "✖ message / → at path" pair per problem, like zod's prettifyError."""
    lines: list[str] = []
    for issue in error.errors(include_url=False):
        path = ".".join(str(part) for part in issue["loc"])
        message = issue["msg"].removeprefix(VALUE_ERROR_PREFIX)
        lines.append(f"✖ {message}" + (f"\n  → at {path}" if path else ""))
    return "\n".join(lines)
