import json
from pathlib import Path

import pytest

from jobnow.cv.profile import create_profile_reader, load_profile, parse_profile
from jobnow.errors import UserError
from tests.helpers import example_profile_data


def test_accepts_the_bundled_example() -> None:
    profile = parse_profile(example_profile_data())
    assert profile.basics.name == "Jan Kowalski"
    assert [e.id for e in profile.experience] == ["acme", "example-labs"]
    assert profile.experience[0].end is None  # current position


def test_fills_optional_lists_with_defaults() -> None:
    profile = parse_profile(
        {"basics": {"name": "A", "headline": "Dev", "email": "a@example.com"}, "summary": "S", "skills": ["React"]}
    )
    assert profile.experience == []
    assert profile.basics.links == []


def test_rejects_bad_dates_and_ids_shared_between_experience_and_projects() -> None:
    data = example_profile_data()
    data["experience"][0]["start"] = "2024-13"
    data["projects"][0]["id"] = "acme"

    expected = '✖ expected YYYY-MM\n  → at experience[0].start\n✖ duplicate id "acme"\n  → at projects[0].id'
    with pytest.raises(UserError) as raised:
        parse_profile(data)
    assert expected in str(raised.value)


@pytest.mark.parametrize("start", ["2024-03\n", "٢٠٢٤-03"])
def test_rejects_dates_the_javascript_regex_rejects(start: str) -> None:
    data = example_profile_data()
    data["experience"][0]["start"] = start

    with pytest.raises(UserError, match="expected YYYY-MM"):
        parse_profile(data)


def test_rejects_null_for_a_field_that_may_only_be_left_out() -> None:
    data = example_profile_data()
    data["basics"]["phone"] = None

    with pytest.raises(UserError, match=r"received null[\s\S]*at basics\.phone"):
        parse_profile(data)


def test_keeps_urls_as_written() -> None:
    data = example_profile_data()
    data["basics"]["links"] = [{"label": "GitHub", "url": "https://github.com"}]
    assert parse_profile(data).basics.links[0].url == "https://github.com"  # no "/" added


def test_explains_how_to_create_a_missing_profile(tmp_path: Path) -> None:
    with pytest.raises(UserError, match=r"profile\.example\.json"):
        load_profile(tmp_path / "no-such-profile.json")


def test_loads_a_profile_from_disk(tmp_path: Path) -> None:
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(example_profile_data()), encoding="utf-8")
    assert "React" in load_profile(path).skills


def test_reader_reads_the_profile_again_on_every_call(tmp_path: Path) -> None:
    data = example_profile_data()
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    read = create_profile_reader(path)
    assert "React" in read().skills

    path.write_text(json.dumps({**data, "skills": ["Go"]}), encoding="utf-8")
    assert read().skills == ["Go"]


@pytest.mark.parametrize(
    ("content", "detail"),
    [
        (None, "not found"),
        ("{ not json", "not valid JSON"),
        (json.dumps({"basics": {}}), r"Invalid profile[\s\S]*summary"),
    ],
)
def test_reader_explains_a_missing_broken_or_invalid_profile(tmp_path: Path, content: str | None, detail: str) -> None:
    path = tmp_path / "profile.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(UserError, match=detail) as raised:
        create_profile_reader(path)()
    assert "profile.example.json" in str(raised.value)
