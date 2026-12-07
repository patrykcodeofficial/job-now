"""Test data shared by several test files."""

from pathlib import Path
from typing import Any

from jobnow.jobs.offer import Offer

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parents[1]


def fixture(name: str) -> str:
    """A saved Eldorado page or sitemap."""
    return (FIXTURES / "eldorado" / name).read_text(encoding="utf-8")


def make_offer(**overrides: Any) -> Offer:
    data: dict[str, Any] = {
        "id": 495509,
        "slug": "495509-junior-frontend-engineer-react-allegro",
        "url": "https://czyjesteldorado.pl/praca/495509-junior-frontend-engineer-react-allegro",
        "title": "Junior Frontend Engineer (React)",
        "company": "Allegro",
        "seniority": "junior",
        "work_modes": ["hybrid"],
        "workload_types": ["full_time"],
        "contract_types": ["employment_contract"],
        "cities": ["Warszawa"],
        "keywords": ["TypeScript", "React"],
        "roles": ["frontend_developer"],
        "categories": ["frontend"],
        "salaries": [
            {
                "contract_type": "employment_contract",
                "period": "month",
                "currency": "PLN",
                "min": 11200,
                "max": 15250,
                "is_estimated": False,
            }
        ],
        "posted_at": "2026-12-04T11:33:43.000Z",
        "is_expired": False,
        "source": "theprotocol.it",
        "description": "Build ads.",
        "details_source": "page_data",
        "sitemap_lastmod": "2026-12-04",
        "fetched_at": "2026-12-07T12:00:00.000Z",
    }
    return Offer.model_validate({**data, **overrides})
