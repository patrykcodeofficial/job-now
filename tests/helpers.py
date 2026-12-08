"""Test data shared by several test files."""

import json
from pathlib import Path
from typing import Any

from jobnow.cv.profile import Profile, parse_profile
from jobnow.cv.tailored import TailoredCv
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


def example_profile_data() -> dict[str, Any]:
    """The bundled example profile (fictional data) as JSON."""
    data: dict[str, Any] = json.loads((ROOT / "profile.example.json").read_text(encoding="utf-8"))
    return data


def example_profile() -> Profile:
    return parse_profile(example_profile_data())


def tailored_cv(**overrides: Any) -> TailoredCv:
    """A valid CV for the example profile; override fields per test (camelCase keys, like the tool input)."""
    return TailoredCv.model_validate({**tailored_cv_input(), **overrides})


def tailored_cv_input() -> dict[str, Any]:
    return {
        "offerId": 7,
        "language": "pl",
        "headline": "Frontend Developer (React, TypeScript)",
        "summary": "Frontend developer z doświadczeniem w React i TypeScript.",
        "skills": [{"name": "Frontend", "skills": ["react", "TypeScript"]}, {"name": "Backend", "skills": ["Node.js"]}],
        "experience": [
            {"id": "example-labs", "highlights": ["Komponenty React w bibliotece UI dla 4 produktów."]},
            {
                "id": "acme",
                "highlights": ["Panel klienta w React i TypeScript dla ok. 5 tys. firm.", "API raportów w Node.js."],
            },
        ],
        "projects": [{"id": "jobnow", "highlights": ["Synchronizacja w tle i migracje SQLite."]}],
    }
