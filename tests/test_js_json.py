import json

import pytest

from jobnow.util.js_json import parse_json


def test_reads_numbers_like_json_parse() -> None:
    assert parse_json('{"a": 5.0, "b": 1.5, "c": 7}') == {"a": 5, "b": 1.5, "c": 7}
    assert isinstance(parse_json("5.0"), int)


@pytest.mark.parametrize("text", ["NaN", "Infinity", "-Infinity", '{"a": NaN}'])
def test_rejects_what_json_parse_rejects(text: str) -> None:
    with pytest.raises(json.JSONDecodeError):
        parse_json(text)
