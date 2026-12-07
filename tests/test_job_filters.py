from collections.abc import Iterator
from typing import Any

import pytest

from jobnow.db.offer_store import OfferStore, create_offer_store
from jobnow.jobs.get_job import GetJob, create_get_job
from jobnow.jobs.offer import Offer
from jobnow.jobs.search import SearchJobs, create_job_search
from jobnow.jobs.types import SearchJobsParams


def pay(contract_type: str, period: str, low: int, high: int, currency: str = "PLN") -> dict[str, Any]:
    return {
        "contract_type": contract_type,
        "period": period,
        "currency": currency,
        "min": low,
        "max": high,
        "is_estimated": False,
    }


def offer(
    offer_id: int,
    title: str,
    cities: list[str],
    contract_types: list[str],
    salaries: list[dict[str, Any]],
    **extra: Any,
) -> Offer:
    return Offer.model_validate(
        {
            "id": offer_id,
            "slug": f"{offer_id}-x",
            "url": f"https://czyjesteldorado.pl/praca/{offer_id}-x",
            "title": title,
            "company": "Acme",
            "seniority": "mid",
            "work_modes": ["office"],
            "workload_types": ["full_time"],
            "contract_types": contract_types,
            "cities": cities,
            "keywords": [],
            "roles": [],
            "categories": ["frontend"],
            "salaries": salaries,
            "posted_at": f"2026-12-0{offer_id % 9}T10:00:00.000Z",
            "is_expired": False,
            "source": "justjoin.it",
            "description": "## Requirements\n- TypeScript",
            "details_source": "page_data",
            "sitemap_lastmod": "2026-12-01",
            "fetched_at": "2026-12-07T00:00:00.000Z",
            **extra,
        }
    )


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    for o in [
        offer(1, "B2B Wroclaw 16-20k", ["Wrocław"], ["b2b"], [pay("b2b", "month", 16000, 20000)]),
        offer(
            2,
            "UoP Wroclaw+Warsaw 12-18k",
            ["Wrocław", "Warszawa"],
            ["employment_contract"],
            [pay("employment_contract", "month", 12000, 18000)],
        ),
        offer(3, "Hourly 100-120", ["Kraków"], ["b2b"], [pay("b2b", "hour", 100, 120)]),  # 16 000 / month
        offer(4, "Daily 700", ["Łódź"], ["b2b"], [pay("b2b", "day", 700, 900)]),  # 14 000 / month
        offer(
            5, "Yearly 240k", ["Gdańsk"], ["employment_contract"], [pay("employment_contract", "year", 240000, 300000)]
        ),  # 20 000 / month
        offer(6, "EUR 5000", ["Dublin"], ["b2b"], [pay("b2b", "month", 5000, 6000, "EUR")]),
        offer(7, "No salary", ["Wrocław"], ["b2b"], []),
        offer(
            8,
            "UoP 10k or B2B 15k",
            ["Warszawa"],
            ["employment_contract", "b2b"],
            [
                pay("employment_contract", "month", 10000, 12000),
                pay("b2b", "month", 15000, 18000),
            ],
        ),
        offer(999, "Expired", ["Wrocław"], ["b2b"], [pay("b2b", "month", 30000, 40000)], is_expired=True),
    ]:
        s.upsert(o)
    yield s
    s.close()


@pytest.fixture
def search(store: OfferStore) -> SearchJobs:
    return create_job_search(store)


@pytest.fixture
def get_job(store: OfferStore) -> GetJob:
    return create_get_job(store)


def titles(search: SearchJobs, **params: Any) -> list[str]:
    return sorted(job.title for job in search(SearchJobsParams.model_validate(params)).jobs)


def test_city_ignores_case_and_polish_letters(search: SearchJobs) -> None:
    assert titles(search, city="wroclaw") == ["B2B Wroclaw 16-20k", "No salary", "UoP Wroclaw+Warsaw 12-18k"]
    assert titles(search, city="LODZ") == ["Daily 700"]
    assert titles(search, city="Berlin") == []


def test_contract_type(search: SearchJobs) -> None:
    assert titles(search, contractType="employment_contract") == [
        "UoP 10k or B2B 15k",
        "UoP Wroclaw+Warsaw 12-18k",
        "Yearly 240k",
    ]


def test_min_salary_uses_the_lower_end_of_a_pln_range_per_month(search: SearchJobs) -> None:
    assert titles(search, minSalary=15000) == [
        "B2B Wroclaw 16-20k",
        "Hourly 100-120",
        "UoP 10k or B2B 15k",
        "Yearly 240k",
    ]
    assert "Daily 700" in titles(search, minSalary=14000)


def test_min_salary_with_contract_type_checks_that_contracts_salary(search: SearchJobs) -> None:
    assert titles(search, minSalary=15000, contractType="employment_contract") == ["Yearly 240k"]
    assert titles(search, minSalary=15000, contractType="b2b") == [
        "B2B Wroclaw 16-20k",
        "Hourly 100-120",
        "UoP 10k or B2B 15k",
    ]


def test_filters_combine_with_and(search: SearchJobs) -> None:
    assert titles(search, city="Wrocław", minSalary=15000) == ["B2B Wroclaw 16-20k"]


def test_get_job_returns_the_full_offer_with_description(get_job: GetJob) -> None:
    job = get_job(1)
    assert job is not None
    assert job.id == 1
    assert job.title == "B2B Wroclaw 16-20k"
    assert job.categories == ["frontend"]
    assert job.description == "## Requirements\n- TypeScript"


def test_get_job_unknown_or_expired_offer_is_none(get_job: GetJob) -> None:
    assert get_job(12345) is None
    assert get_job(999) is None
