from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from jobnow.applications.application_store import Application, ApplicationStore, create_application_store
from jobnow.cv.match import match_skills
from jobnow.cv.match_jobs import MatchJobs, create_match_jobs
from jobnow.cv.types import MatchJobsParams, MatchJobsResult, SkillMatch
from jobnow.db.offer_store import OfferStore, create_offer_store
from jobnow.jobs.offer import Offer
from tests.helpers import example_profile, make_offer

PROFILE = example_profile()


def test_scores_the_share_of_offer_technologies_found_in_the_profile() -> None:
    assert match_skills(["TypeScript", "React", "Node.js"], ["React", "typescript", "Java", "Kafka"]) == SkillMatch(
        score=0.5, matched=["React", "typescript"], missing=["Java", "Kafka"]
    )


def test_ignores_case_polish_letters_and_duplicates() -> None:
    result = match_skills(["Język SQL"], ["JĘZYK sql", "język SQL"])
    assert (result.score, result.missing) == (1, [])


def test_treats_spelling_variants_of_one_technology_as_the_same_skill() -> None:
    offer_keywords = ["React.js", "ReactJS", "NodeJS", "Node", "Vue.js", "JS", "TS", "Postgres"]
    assert match_skills(
        ["React", "Node.js", "Vue", "JavaScript", "TypeScript", "PostgreSQL"], offer_keywords
    ) == SkillMatch(
        score=1,
        matched=["React.js", "NodeJS", "Vue.js", "JS", "TS", "Postgres"],  # ReactJS and Node count once
        missing=[],
    )


def test_keeps_different_technologies_apart() -> None:
    result = match_skills(["React", "JavaScript"], ["React Native", "Java", "Next.js"])
    assert (result.score, result.missing) == (0, ["React Native", "Java", "Next.js"])


def test_gives_0_to_offers_without_technologies_and_rounds_to_2_decimals() -> None:
    assert match_skills(["React"], []) == SkillMatch(score=0, matched=[], missing=[])
    assert match_skills(["A"], ["A", "B", "C"]).score == 0.33


def offer(offer_id: int, **fields: Any) -> Offer:
    defaults: dict[str, Any] = {
        "id": offer_id, "slug": f"{offer_id}-x", "url": f"https://czyjesteldorado.pl/praca/{offer_id}-x",
        "title": "Developer", "company": "Acme", "seniority": "mid", "work_modes": ["office"],
        "contract_types": ["b2b"], "keywords": [], "roles": [], "categories": [], "salaries": [],
        "posted_at": "2026-12-01T10:00:00.000Z", "source": "justjoin.it", "description": "Long text",
    }  # fmt: skip
    return make_offer(**{**defaults, **fields})


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    for o in [
        offer(1, title="Half", keywords=["React", "Java"], posted_at="2026-12-07T10:00:00.000Z"),
        offer(2, title="Full old", keywords=["React", "TypeScript"], posted_at="2026-12-01T10:00:00.000Z"),
        offer(3, title="Full new", keywords=["React", "TypeScript"], posted_at="2026-12-05T10:00:00.000Z"),
        offer(4, title="Full single", keywords=["React"], posted_at="2026-12-06T10:00:00.000Z"),
        offer(5, title="None", keywords=["Java"], seniority="junior"),
        offer(6, title="No keywords", keywords=[], seniority="junior", posted_at=None),
        offer(7, title="Expired full", keywords=["React", "TypeScript"], is_expired=True),
    ]:
        s.upsert(o)
    yield s
    s.close()


@pytest.fixture
def applications(tmp_path: Path) -> ApplicationStore:
    return create_application_store(tmp_path / "applications.json")


@pytest.fixture
def match_jobs(store: OfferStore, applications: ApplicationStore) -> MatchJobs:
    return create_match_jobs(store, applications)


def run(match_jobs: MatchJobs, **params: Any) -> MatchJobsResult:
    return match_jobs(PROFILE, MatchJobsParams.model_validate(params))


def titles(match_jobs: MatchJobs, **params: Any) -> list[str]:
    return [job.title for job in run(match_jobs, **params).jobs]


def test_ranks_by_score_then_matched_count_then_newest_and_skips_expired(match_jobs: MatchJobs) -> None:
    assert titles(match_jobs) == ["Full new", "Full old", "Full single", "Half", "None", "No keywords"]


def test_returns_summaries_with_the_match_and_the_total(match_jobs: MatchJobs) -> None:
    result = run(match_jobs, limit=1)
    assert (result.shown, result.offset, result.total) == (1, 0, 6)
    job = result.jobs[0]
    assert (job.title, job.company) == ("Full new", "Acme")
    assert job.match == SkillMatch(score=1, matched=["React", "TypeScript"], missing=[])
    assert "description" not in job.model_dump()
    assert result.database.offers == 7


def test_applies_the_search_jobs_filters_and_pagination(match_jobs: MatchJobs) -> None:
    assert titles(match_jobs, seniority="junior") == ["None", "No keywords"]
    assert titles(match_jobs, keyword="java") == ["Half", "None"]
    assert titles(match_jobs, limit=2, offset=2) == ["Full single", "Half"]


def test_skips_offers_the_user_applied_to_unless_include_applied(
    match_jobs: MatchJobs, applications: ApplicationStore
) -> None:
    # "Full new" is offer 3; an applied offer that is no longer in the database is ignored.
    for offer_id in (3, 999):
        applications.add(
            Application(offer_id=offer_id, title="T", company="C", url="https://example.com", applied_on="2026-12-07")
        )

    assert titles(match_jobs) == ["Full old", "Full single", "Half", "None", "No keywords"]
    assert run(match_jobs).total == 5
    assert titles(match_jobs, includeApplied=True) == [
        "Full new", "Full old", "Full single", "Half", "None", "No keywords",
    ]  # fmt: skip
