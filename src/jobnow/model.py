from typing import Annotated, Any, Final, TypeVar

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    SerializerFunctionWrapHandler,
    StringConstraints,
    ValidationError,
    model_serializer,
)
from pydantic.alias_generators import to_camel

T = TypeVar("T")

NonEmpty = Annotated[str, StringConstraints(min_length=1)]
"""Text that may not be empty (zod: z.string().min(1))."""

Trimmed = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
"""Trimmed text that may not be empty (zod: z.string().trim().min(1))."""

MAX_SAFE_INTEGER: Final = 2**53 - 1
"""The largest integer zod's .int() accepts (JavaScript's Number.MAX_SAFE_INTEGER)."""

PositiveSafeInt = Annotated[int, Field(gt=0, le=MAX_SAFE_INTEGER)]
"""Positive integer input (ids, amounts) with the same upper limit as in the Node version (and safe for SQLite)."""


def reject_null(value: Any) -> Any:
    if value is None:
        raise ValueError("expected a value, received null; leave the field out instead")
    return value


Omittable = Annotated[T | None, BeforeValidator(reject_null)]
"""Optional input: may be left out, but not sent as null (zod: .optional()). Absent = None."""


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


def issue_path(loc: tuple[int | str, ...]) -> str:
    """("experience", 0, "start") -> "experience[0].start", the way zod writes paths."""
    path = ""
    for part in loc:
        path += f"[{part}]" if isinstance(part, int) else f".{part}" if path else part
    return path


def format_validation_error(error: ValidationError) -> str:
    """One "✖ message / → at path" pair per problem, like zod's prettifyError."""
    lines: list[str] = []
    for issue in error.errors(include_url=False):
        path = issue_path(issue["loc"])
        message = issue["msg"].removeprefix(VALUE_ERROR_PREFIX)
        lines.append(f"✖ {message}" + (f"\n  → at {path}" if path else ""))
    return "\n".join(lines)
