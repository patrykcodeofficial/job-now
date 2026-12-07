import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from jobnow.applications.application_store import AddResult, Application, create_application_store


def entry(offer_id: int, applied_on: str = "2026-12-07") -> Application:
    return Application(
        offer_id=offer_id,
        title=f"Developer {offer_id}",
        company="Acme",
        url=f"https://czyjesteldorado.pl/praca/{offer_id}-x",
        applied_on=applied_on,
    )


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "data" / "applications.json"


def test_treats_a_missing_file_as_no_applications_and_does_not_create_it(path: Path) -> None:
    assert create_application_store(path).list_all() == []
    assert not path.exists()


def test_saves_an_entry_creating_its_folder_without_leftover_temp_files(path: Path) -> None:
    store = create_application_store(path)
    assert store.add(entry(7)) == AddResult(application=entry(7), added=True)

    assert json.loads(path.read_text(encoding="utf-8")) == {"applications": [entry(7).model_dump()]}
    assert b"\r\n" not in path.read_bytes()
    assert [p.name for p in path.parent.iterdir()] == ["applications.json"]
    assert store.list_all() == [entry(7)]


def test_returns_the_existing_entry_instead_of_adding_the_same_offer_twice(path: Path) -> None:
    store = create_application_store(path)
    store.add(entry(7, "2026-12-01"))

    assert store.add(entry(7, "2026-12-07")) == AddResult(application=entry(7, "2026-12-01"), added=False)
    assert store.list_all() == [entry(7, "2026-12-01")]


def test_lists_newest_first_and_on_the_same_day_the_later_entry_first(path: Path) -> None:
    store = create_application_store(path)
    for e in [entry(1, "2026-12-05"), entry(2, "2026-12-07"), entry(3, "2026-12-05"), entry(4, "2026-12-07")]:
        store.add(e)
    assert [a.offer_id for a in store.list_all()] == [4, 2, 3, 1]


def test_rereads_the_file_before_writing_so_entries_from_another_process_are_kept(path: Path) -> None:
    first = create_application_store(path)
    second = create_application_store(path)  # e.g. a server started by a second AI client
    first.add(entry(1))
    second.add(entry(2))
    first.add(entry(3))

    assert [a.offer_id for a in first.list_all()] == [3, 2, 1]


def test_keeps_every_entry_when_adds_run_in_parallel(path: Path) -> None:
    store = create_application_store(path)
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(lambda offer_id: store.add(entry(offer_id)), [1, 2, 3, 4, 5]))
    assert sorted(a.offer_id for a in store.list_all()) == [1, 2, 3, 4, 5]


def test_reports_a_corrupt_file_clearly_and_never_overwrites_it(tmp_path: Path) -> None:
    (tmp_path / "broken.json").write_text("{ not json", encoding="utf-8")
    invalid_content = json.dumps({"applications": [{"offerId": "7", "title": "X"}]})
    (tmp_path / "invalid.json").write_text(invalid_content, encoding="utf-8")
    broken = create_application_store(tmp_path / "broken.json")
    invalid = create_application_store(tmp_path / "invalid.json")

    with pytest.raises(ValueError, match=r"broken\.json is not valid JSON[\s\S]*Fix the file by hand"):
        broken.list_all()
    with pytest.raises(ValueError, match="not valid JSON"):
        broken.add(entry(8))
    with pytest.raises(ValueError, match=r"Invalid applications file[\s\S]*offerId[\s\S]*company"):
        invalid.list_all()
    with pytest.raises(ValueError, match="Invalid applications file"):
        invalid.add(entry(8))

    assert (tmp_path / "broken.json").read_text(encoding="utf-8") == "{ not json"
    assert (tmp_path / "invalid.json").read_text(encoding="utf-8") == invalid_content


@pytest.mark.parametrize("applied_on", ["2026-02-30", "2026-13-01", "2026-1-1", "2026-12-07\n"])
def test_accepts_only_real_calendar_dates_like_the_node_version(tmp_path: Path, applied_on: str) -> None:
    data = {"applications": [{**entry(7).model_dump(), "appliedOn": applied_on}]}
    (tmp_path / "a.json").write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match=r"Invalid ISO date\n  → at applications\[0\]\.appliedOn"):
        create_application_store(tmp_path / "a.json").list_all()


def test_reads_a_whole_float_offer_id_like_the_node_version(tmp_path: Path) -> None:
    data = {"applications": [{**entry(7).model_dump(), "offerId": 7.0}]}
    (tmp_path / "a.json").write_text(json.dumps(data), encoding="utf-8")

    assert create_application_store(tmp_path / "a.json").list_all() == [entry(7)]
