"""JSON read the way the Node version reads it (JavaScript's JSON.parse)."""

import json
from typing import Any


def _number(text: str) -> int | float:
    """JavaScript has one number type: 5.0 is the number 5, and is written back as 5."""
    value = float(text)
    return int(value) if value.is_integer() else value


def _reject(name: str) -> Any:
    raise json.JSONDecodeError(f"{name} is not valid JSON", name, 0)


def parse_json(text: str) -> Any:
    """json.loads, but 5.0 becomes 5 and NaN / Infinity are errors, as in JSON.parse."""
    return json.loads(text, parse_float=_number, parse_constant=_reject)
