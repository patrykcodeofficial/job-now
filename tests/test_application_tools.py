import json
import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent

from jobnow.applications.application_store import create_application_store
from jobnow.applications.mark_applied import create_mark_applied
from jobnow.cv.match_jobs import create_match_jobs
from jobnow.db.offer_store import OfferStore, create_offer_store
from jobnow.tools.applications import list_applications_tool, mark_applied_tool
from jobnow.tools.cv import match_jobs_tool
from jobnow.tools.registry import create_mcp_server
from tests.helpers import example_profile, make_offer

APPLIED_7 = {
    "offerId": 7,
    "title": "React Developer",
    "company": "Acme",
    "url": "https://czyjesteldorado.pl/praca/7-x",
    "appliedOn": "2026-12-07",
}


@dataclass
class Clock:
    moment: datetime = field(default_factory=lambda: datetime(2026, 12, 7, 23, 30))  # late evening: still the 7th

    def __call__(self) -> datetime:
        return self.moment


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    s.upsert(
        make_offer(id=7, slug="7-x", url=APPLIED_7["url"], title="React Developer", company="Acme",
                   keywords=["React", "TypeScript"], posted_at="2026-12-02T10:00:00.000Z")
    )  # fmt: skip
    s.upsert(
        make_offer(id=8, slug="8-x", url="https://czyjesteldorado.pl/praca/8-x", title="Vue Developer",
                   company="Beta", keywords=["Vue", "Java"], posted_at="2026-12-01T10:00:00.000Z")
    )  # fmt: skip
    yield s
    s.close()


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "applications.json"


@asynccontextmanager
async def connect(store: OfferStore, path: Path, clock: Clock) -> AsyncIterator[Client]:
    applications = create_application_store(path)
    tools = [
        mark_applied_tool(create_mark_applied(store, applications, clock)),
        list_applications_tool(applications),
        match_jobs_tool(create_match_jobs(store, applications), example_profile),
    ]
    async with Client(create_mcp_server("test", "0.0.0", tools, lambda _m: None)) as client:
        yield client


def text(result: CallToolResult) -> str:
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


def saved(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


async def test_mark_applied_copies_title_company_and_url_with_todays_date(store: OfferStore, path: Path) -> None:
    async with connect(store, path, Clock()) as client:
        result = await client.call_tool("mark_applied", {"offerId": 7})

    assert not result.is_error
    assert result.structured_content == {**APPLIED_7, "alreadyMarked": False}
    assert saved(path) == {"applications": [APPLIED_7]}


async def test_mark_applied_returns_the_saved_entry_even_after_the_sync_deleted_the_offer(
    store: OfferStore, path: Path
) -> None:
    clock = Clock()
    async with connect(store, path, clock) as client:
        await client.call_tool("mark_applied", {"offerId": 7})
        clock.moment = datetime(2026, 12, 9, 12, 0)
        store.remove([7])

        again = await client.call_tool("mark_applied", {"offerId": 7})

    assert not again.is_error
    assert again.structured_content == {**APPLIED_7, "alreadyMarked": True}
    assert saved(path) == {"applications": [APPLIED_7]}


async def test_mark_applied_rejects_an_unknown_offer_and_saves_nothing(store: OfferStore, path: Path) -> None:
    async with connect(store, path, Clock()) as client:
        result = await client.call_tool("mark_applied", {"offerId": 404})
        listed = await client.call_tool("list_applications", {})

    assert result.is_error
    assert text(result).startswith("Offer 404 not found in the local database")
    assert listed.structured_content == {"applications": [], "total": 0}


async def test_list_applications_returns_every_entry_newest_first(store: OfferStore, path: Path) -> None:
    clock = Clock()
    async with connect(store, path, clock) as client:
        assert (await client.call_tool("list_applications", {})).structured_content == {"applications": [], "total": 0}
        await client.call_tool("mark_applied", {"offerId": 7})
        clock.moment = datetime(2026, 12, 8, 9, 0)
        await client.call_tool("mark_applied", {"offerId": 8})

        result = await client.call_tool("list_applications", {})

    assert not result.is_error
    assert result.structured_content == {
        "applications": [
            {"offerId": 8, "title": "Vue Developer", "company": "Beta", "url": "https://czyjesteldorado.pl/praca/8-x",
             "appliedOn": "2026-12-08"},
            APPLIED_7,
        ],
        "total": 2,
    }  # fmt: skip


async def test_match_jobs_leaves_out_applied_offers_unless_include_applied(store: OfferStore, path: Path) -> None:
    async with connect(store, path, Clock()) as client:

        async def ids(**params: Any) -> list[int]:
            result = await client.call_tool("match_jobs", params)
            return [job["id"] for job in result.structured_content["jobs"]]

        assert await ids() == [7, 8]
        await client.call_tool("mark_applied", {"offerId": 7})
        assert await ids() == [8]
        assert await ids(includeApplied=True) == [7, 8]


async def test_all_three_report_a_corrupt_applications_file_and_leave_it_as_it_was(
    store: OfferStore, path: Path
) -> None:
    path.write_text("{ not json", encoding="utf-8")
    async with connect(store, path, Clock()) as client:
        for name, arguments in [("mark_applied", {"offerId": 7}), ("list_applications", {}), ("match_jobs", {})]:
            result = await client.call_tool(name, arguments)
            assert result.is_error
            assert re.match(rf"{name} failed: Applications file at .* is not valid JSON", text(result))
    assert path.read_text(encoding="utf-8") == "{ not json"
