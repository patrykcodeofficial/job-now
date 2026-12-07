from collections.abc import Iterator
from typing import Any

import pytest

from jobnow.db.offer_store import OfferStore, create_offer_store
from jobnow.jobs.offer import Offer
from jobnow.jobs.search import SearchJobs, create_job_search
from jobnow.jobs.types import SearchJobsParams, SearchJobsResult
from jobnow.sync.meta import META_LAST_COMPLETED_AT, META_LAST_SITEMAP_AT, META_SITEMAP_OFFERS
from tests.helpers import make_offer


def offer(offer_id: int, **fields: Any) -> Offer:
    defaults: dict[str, Any] = {
        "id": offer_id,
        "slug": f"{offer_id}-x",
        "url": f"https://czyjesteldorado.pl/praca/{offer_id}-x",
        "title": "Developer",
        "company": "Acme",
        "seniority": "mid",
        "work_modes": ["office"],
        "contract_types": ["b2b"],
        "keywords": [],
        "roles": [],
        "categories": [],
        "salaries": [],
        "posted_at": "2026-12-01T10:00:00.000Z",
        "source": "justjoin.it",
        "description": "Long text",
    }
    return make_offer(**{**defaults, **fields})


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    for o in [
        offer(
            1,
            title="Java Developer",
            keywords=["Java", "Spring"],
            seniority="senior",
            posted_at="2026-12-05T10:00:00.000Z",
        ),
        offer(
            2,
            title="JavaScript Developer",
            keywords=["JavaScript"],
            work_modes=["remote"],
            posted_at="2026-12-06T10:00:00.000Z",
        ),
        offer(
            3,
            title="React Native Developer",
            keywords=["React Native", "TypeScript"],
            work_modes=["hybrid", "remote"],
            posted_at="2026-12-07T10:00:00.000Z",
        ),
        offer(
            4,
            title="Backend Engineer",
            keywords=["Node.js"],
            roles=["backend_developer"],
            seniority="junior",
            posted_at="2026-12-04T10:00:00.000Z",
        ),
        offer(5, title="Old React Dev", keywords=["React"], is_expired=True),
    ]:
        s.upsert(o)
    yield s
    s.close()


@pytest.fixture
def search(store: OfferStore) -> SearchJobs:
    return create_job_search(store)


def run(search: SearchJobs, **params: Any) -> SearchJobsResult:
    """Same parsing (defaults) the MCP server applies to tool input."""
    return search(SearchJobsParams.model_validate(params))


def titles(search: SearchJobs, **params: Any) -> list[str]:
    return [job.title for job in run(search, **params).jobs]


def test_matches_whole_words_java_is_not_javascript(search: SearchJobs) -> None:
    assert titles(search, keyword="java") == ["Java Developer"]
    assert titles(search, keyword="JavaScript") == ["JavaScript Developer"]


def test_requires_every_word_and_matches_technologies_and_roles(search: SearchJobs) -> None:
    assert titles(search, keyword="react native") == ["React Native Developer"]
    assert titles(search, keyword="node") == ["Backend Engineer"]
    assert titles(search, keyword="backend") == ["Backend Engineer"]


def test_filters_by_seniority_and_remote(search: SearchJobs) -> None:
    assert titles(search, seniority="junior") == ["Backend Engineer"]
    assert titles(search, remote=True) == ["React Native Developer", "JavaScript Developer"]
    assert titles(search, remote=False) == ["Java Developer", "Backend Engineer"]


def test_lists_newest_first_skips_expired_pages_with_limit_offset(search: SearchJobs) -> None:
    assert titles(search) == ["React Native Developer", "JavaScript Developer", "Java Developer", "Backend Engineer"]

    page = run(search, limit=2, offset=1)
    assert [job.title for job in page.jobs] == ["JavaScript Developer", "Java Developer"]
    assert (page.shown, page.offset, page.total) == (2, 1, 4)


def test_reports_database_status(store: OfferStore, search: SearchJobs) -> None:
    assert run(search).database.model_dump() == {
        "offers": 5,
        "sitemapOffers": None,
        "lastSitemapAt": None,
        "lastSyncAt": None,
    }

    store.set_meta(META_SITEMAP_OFFERS, "15142")
    store.set_meta(META_LAST_SITEMAP_AT, "2026-12-07T13:00:00.000Z")
    store.set_meta(META_LAST_COMPLETED_AT, "2026-12-07T12:00:00.000Z")
    assert run(search).database.model_dump() == {
        "offers": 5,
        "sitemapOffers": 15142,
        "lastSitemapAt": "2026-12-07T13:00:00.000Z",
        "lastSyncAt": "2026-12-07T12:00:00.000Z",
    }


def test_leaves_the_description_out_of_results(search: SearchJobs) -> None:
    assert "description" not in run(search, keyword="java").jobs[0].model_dump()
