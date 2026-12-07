import json
import re
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from jobnow.jobs.offer import Salary
from jobnow.sources.eldorado.offer_page import parse_offer_page
from jobnow.sources.eldorado.sitemap import SitemapEntry
from tests.helpers import fixture

# Real pages, trimmed to JSON-LD + Next.js data scripts.
ALLEGRO_HTML = fixture("offer-page-allegro.html")
NO_SALARY_HTML = fixture("offer-page-no-salary.html")

ALLEGRO_ENTRY = SitemapEntry(
    id=495509,
    url="https://czyjesteldorado.pl/praca/495509-junior-frontend-engineer-react-allegro",
    lastmod="2026-12-04",
)
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
DEV_ENTRY = SitemapEntry(id=1, url="https://czyjesteldorado.pl/praca/1-dev-acme", lastmod=None)


def without_page_data(html: str) -> str:
    """Removes Next.js data so only JSON-LD is left."""
    return re.sub(r"<script>self\.__next_f\.push[\s\S]*?</script>", "", html)


def script(chunk: str) -> str:
    return f"<script>self.__next_f.push([1,{json.dumps(chunk, ensure_ascii=False)}])</script>"


def test_page_data_maps_all_fields() -> None:
    offer = parse_offer_page(ALLEGRO_HTML, ALLEGRO_ENTRY, NOW)

    assert offer.model_dump(exclude={"roles", "description"}) == {
        "id": 495509,
        "slug": "495509-junior-frontend-engineer-react-allegro",
        "url": ALLEGRO_ENTRY.url,
        "title": "Junior Frontend Engineer (React)",
        "company": "Allegro",
        "seniority": "junior",
        "workModes": ["hybrid"],
        "workloadTypes": ["full_time"],
        "contractTypes": ["employment_contract"],
        "cities": ["Warszawa"],
        "keywords": ["JavaScript", "TypeScript", "React", "macOS"],
        "categories": ["frontend"],
        "salaries": [
            {
                "contractType": "employment_contract",
                "period": "month",
                "currency": "PLN",
                "min": 11200,
                "max": 15250,
                "isEstimated": False,
            }
        ],
        "postedAt": "2026-12-04T11:33:43.000Z",
        "isExpired": False,
        "source": "theprotocol.it",
        "detailsSource": "page_data",
        "sitemapLastmod": "2026-12-04",
        "fetchedAt": "2026-12-07T12:00:00.000Z",
    }
    assert "frontend_developer" in offer.roles
    assert offer.description is not None
    assert "advertising ecosystem" in offer.description
    assert "## Requirements" in offer.description


def test_returns_empty_salaries_when_salary_is_not_disclosed() -> None:
    entry = SitemapEntry(
        id=382232, url="https://czyjesteldorado.pl/praca/382232-react-native-fe-developer-it-match", lastmod=None
    )
    offer = parse_offer_page(NO_SALARY_HTML, entry, NOW)
    assert offer.salaries == []
    assert offer.company == "IT MATCH"


def test_drops_salary_entries_without_numbers_and_keeps_is_estimated() -> None:
    job = {
        "id": 1,
        "title": "Dev",
        "company": {"name": "Acme"},
        "salary": [
            {
                "contractType": "employment_contract",
                "period": "month",
                "currency": "PLN",
                "min": None,
                "max": None,
                "isEstimated": False,
            },
            {
                "contractType": "b2b",
                "period": "month",
                "currency": "PLN",
                "min": 20000,
                "max": 25000,
                "isEstimated": True,
            },
        ],
        "isExpired": False,
    }
    html = script(f'1:["$","div",null,{{"job":{json.dumps(job)}}}]')

    offer = parse_offer_page(html, DEV_ENTRY, NOW)

    assert offer.salaries == [
        Salary(contract_type="b2b", period="month", currency="PLN", min=20000, max=25000, is_estimated=True)
    ]


def test_reads_long_description_sections_from_text_rows() -> None:
    # Multi-byte letters and an emoji: the row length counts UTF-8 bytes, not characters.
    requirements = "- TypeScript i React\n- Język polski (żółć) 🚀"
    job = {
        "id": 1,
        "title": "Dev",
        "company": {"name": "Acme"},
        "isExpired": False,
        "description": {
            "summary": "$$100 bonus",
            "requirements": "$2d",
            "responsibilities": "$7f",
            "benefits": "$undefined",
        },
    }
    text_row = f"2d:T{len(requirements.encode()):x},{requirements}"
    html = script(f'1:["$","div",null,{{"job":{json.dumps(job)}}}]\n') + script(f'{text_row}3:["$","p"]\n')

    offer = parse_offer_page(html, DEV_ENTRY, NOW)

    # "$$" unescaped, "$2d" resolved, unknown row "$7f" and "$undefined" dropped.
    assert offer.description == f"$100 bonus\n\n## Requirements\n{requirements}"


def test_throws_when_the_page_belongs_to_a_different_offer() -> None:
    with pytest.raises(ValueError, match="!= sitemap id"):
        parse_offer_page(ALLEGRO_HTML, replace(ALLEGRO_ENTRY, id=1), NOW)


def test_uses_json_ld_when_page_data_is_missing() -> None:
    offer = parse_offer_page(without_page_data(ALLEGRO_HTML), ALLEGRO_ENTRY, NOW)

    assert offer.id == 495509
    assert offer.title == "Junior Frontend Engineer (React)"
    assert offer.company == "Allegro"
    assert offer.seniority is None
    assert offer.work_modes == []
    assert offer.workload_types == ["full_time"]
    assert offer.cities == ["Warszawa"]
    assert offer.salaries == [
        Salary(contract_type=None, period="month", currency="PLN", min=11200, max=15250, is_estimated=False)
    ]
    assert offer.posted_at == "2026-12-04"
    assert offer.source is None
    assert offer.details_source == "json_ld"
    assert offer.description is not None
    assert "advertising ecosystem" in offer.description


def test_throws_when_neither_page_data_nor_json_ld_is_present() -> None:
    with pytest.raises(ValueError, match="No offer data"):
        parse_offer_page("<html></html>", ALLEGRO_ENTRY, NOW)


def test_page_data_with_a_number_sent_as_text_is_not_trusted_like_in_the_node_version() -> None:
    html = ALLEGRO_HTML.replace('\\"id\\":495509', '\\"id\\":\\"495509\\"')
    assert parse_offer_page(html, ALLEGRO_ENTRY, NOW).details_source == "json_ld"


def test_whole_floats_in_page_data_are_stored_as_whole_numbers_like_in_javascript() -> None:
    html = ALLEGRO_HTML.replace('\\"max\\":15250', '\\"max\\":15250.0')
    [salary] = parse_offer_page(html, ALLEGRO_ENTRY, NOW).salaries
    assert json.dumps(salary.max) == "15250"
