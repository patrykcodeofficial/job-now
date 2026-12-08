from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from jobnow.db.offer_store import OfferCandidate, OfferFilter, OfferStore, create_offer_store
from tests.helpers import make_offer


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    yield s
    s.close()


def test_stores_and_reads_back_an_offer_unchanged(store: OfferStore) -> None:
    store.upsert(make_offer())
    assert store.get(495509) == make_offer()
    assert store.count() == 1


def test_returns_none_for_an_unknown_id(store: OfferStore) -> None:
    assert store.get(1) is None


def test_upsert_updates_an_existing_offer(store: OfferStore) -> None:
    store.upsert(make_offer())
    store.upsert(make_offer(title="Changed", salaries=[], sitemap_lastmod="2026-12-06"))
    saved = store.get(495509)
    assert saved is not None
    assert saved.title == "Changed"
    assert saved.salaries == []
    assert store.count() == 1


def test_removes_offers_and_lists_stored_ids(store: OfferStore) -> None:
    store.upsert(make_offer(id=1, sitemap_lastmod="2026-12-01"))
    store.upsert(make_offer(id=2, sitemap_lastmod=None))
    store.upsert(make_offer(id=3))

    assert store.remove([1, 3, 999]) == 2
    assert store.ids() == {2}


def test_marks_offers_expired_deleting_a_stored_one_and_forgets_them(store: OfferStore) -> None:
    store.upsert(make_offer(id=1))

    store.mark_expired(1, "2026-12-08T10:00:00.000Z")
    store.mark_expired(7, "2026-12-08T10:00:00.000Z")
    store.mark_expired(7, "2026-12-09T10:00:00.000Z")  # again: still one entry

    assert store.ids() == set()
    assert store.expired_ids() == {1, 7}
    assert store.forget_expired([7, 999]) == 1
    assert store.expired_ids() == {1}


def test_lists_filtered_non_expired_candidates_newest_first(store: OfferStore) -> None:
    store.upsert(make_offer(id=1, keywords=["Java"], posted_at="2026-12-01T10:00:00.000Z"))
    store.upsert(make_offer(id=2, posted_at=None))
    store.upsert(make_offer(id=3, keywords=["React"], posted_at="2026-12-05T10:00:00.000Z"))
    store.upsert(make_offer(id=4, is_expired=True))
    store.upsert(make_offer(id=5, seniority="senior"))

    assert store.candidates(OfferFilter(seniority="junior")) == [
        OfferCandidate(id=3, keywords=["React"], posted_at="2026-12-05T10:00:00.000Z"),
        OfferCandidate(id=1, keywords=["Java"], posted_at="2026-12-01T10:00:00.000Z"),
        OfferCandidate(id=2, keywords=["TypeScript", "React"], posted_at=None),
    ]
    assert [c.id for c in store.candidates(OfferFilter(terms=["java"]))] == [1]


def test_keeps_meta_values(store: OfferStore) -> None:
    assert store.get_meta("lastSitemapSync") is None
    store.set_meta("lastSitemapSync", "2026-12-07T12:00:00.000Z")
    store.set_meta("lastSitemapSync", "2026-12-07T18:00:00.000Z")
    assert store.get_meta("lastSitemapSync") == "2026-12-07T18:00:00.000Z"


def test_persists_to_a_file_and_creates_missing_directories(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "offers.sqlite"
    file_store = create_offer_store(path)
    file_store.upsert(make_offer())
    file_store.close()

    reopened = create_offer_store(path)
    saved = reopened.get(495509)
    assert saved is not None
    assert saved.company == "Allegro"
    reopened.close()


def test_stores_json_columns_like_the_node_version(tmp_path: Path) -> None:
    """Compact camelCase JSON with raw UTF-8: both versions can share one database file."""
    path = tmp_path / "offers.sqlite"
    file_store = create_offer_store(path)
    file_store.upsert(make_offer(cities=["Łódź"]))
    file_store.close()

    import sqlite3

    row = sqlite3.connect(path).execute("SELECT cities, salaries, search_tokens FROM offers").fetchone()
    assert row[0] == '["Łódź"]'
    assert row[1] == (
        '[{"contractType":"employment_contract","period":"month","currency":"PLN","min":11200,"max":15250,'
        '"isEstimated":false}]'
    )
    assert row[2] == " junior frontend engineer react allegro typescript developer "


def test_lock_one_owner_at_a_time_expires_can_be_released(store: OfferStore) -> None:
    ttl = 1000
    assert store.try_acquire_lock("sync", "A", ttl, 0)
    assert not store.try_acquire_lock("sync", "B", ttl, 500)  # held by A
    assert store.try_acquire_lock("sync", "A", ttl, 900)  # A extends to 1900
    assert not store.try_acquire_lock("sync", "B", ttl, 1500)
    assert store.try_acquire_lock("sync", "B", ttl, 2000)  # A's lease expired

    store.release_lock("sync", "A")  # not the owner -> no effect
    assert not store.try_acquire_lock("sync", "A", ttl, 2100)
    store.release_lock("sync", "B")
    assert store.try_acquire_lock("sync", "A", ttl, 2100)


def test_rejects_invalid_offers() -> None:
    with pytest.raises(ValidationError):
        make_offer(id=1.5)
