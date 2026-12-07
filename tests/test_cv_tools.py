from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import Client
from mcp.types import TextContent

from jobnow.applications.application_store import create_application_store
from jobnow.cv.match_jobs import create_match_jobs
from jobnow.cv.profile import Profile, ReadProfile
from jobnow.db.offer_store import OfferStore, create_offer_store
from jobnow.errors import UserError
from jobnow.tools.cv import get_profile_tool, match_jobs_tool
from jobnow.tools.registry import create_mcp_server
from tests.helpers import example_profile, make_offer

PROFILE = example_profile()
MISSING = "Profile not found at /x/profile.json. Copy profile.example.json there and fill it in."


def missing_profile() -> Profile:
    raise UserError(MISSING)


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    s.upsert(make_offer(id=7, keywords=["React", "TypeScript", "GraphQL"]))
    yield s
    s.close()


@asynccontextmanager
async def connect(read_profile: ReadProfile, store: OfferStore, tmp_path: Path) -> AsyncIterator[Client]:
    """Real MCP round trip, so input/output schemas are checked by the SDK."""
    applications = create_application_store(tmp_path / "applications.json")  # never written: no applications
    tools = [match_jobs_tool(create_match_jobs(store, applications), read_profile), get_profile_tool(read_profile)]
    async with Client(create_mcp_server("test", "0.0.0", tools, lambda _m: None)) as client:
        yield client


async def test_match_jobs_ranks_offers_against_the_profile(store: OfferStore, tmp_path: Path) -> None:
    async with connect(lambda: PROFILE, store, tmp_path) as client:
        result = await client.call_tool("match_jobs", {"seniority": "junior"})
    assert not result.is_error
    assert result.structured_content["total"] == 1
    [job] = result.structured_content["jobs"]
    assert job["id"] == 7
    assert job["match"] == {"score": 0.67, "matched": ["React", "TypeScript"], "missing": ["GraphQL"]}


async def test_get_profile_returns_the_profile(store: OfferStore, tmp_path: Path) -> None:
    async with connect(lambda: PROFILE, store, tmp_path) as client:
        result = await client.call_tool("get_profile", {})
    assert not result.is_error
    assert result.structured_content["basics"]["name"] == "Jan Kowalski"
    assert result.structured_content["skills"] == PROFILE.skills


async def test_both_report_a_missing_profile_as_a_readable_error(store: OfferStore, tmp_path: Path) -> None:
    async with connect(missing_profile, store, tmp_path) as client:
        for name in ("get_profile", "match_jobs"):
            result = await client.call_tool(name, {})
            assert result.is_error
            assert result.content == [TextContent(text=MISSING)]
