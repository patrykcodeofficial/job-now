"""Real MCP round trips (in memory), so the SDK checks the input and output schemas."""

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from mcp import Client
from mcp.types import TextContent, ToolAnnotations

from jobnow.db.offer_store import OfferStore, create_offer_store
from jobnow.jobs.get_job import create_get_job
from jobnow.jobs.search import create_job_search
from jobnow.model import Model
from jobnow.tools.jobs import get_job_tool, search_jobs_tool
from jobnow.tools.registry import ToolSpec, create_mcp_server
from tests.helpers import make_offer


class Empty(Model):
    pass


def failing_tool() -> ToolSpec:
    async def run(_arguments: dict[str, Any]) -> Model:
        raise RuntimeError("boom")

    return ToolSpec(
        name="broken",
        title="Broken",
        description="Always fails",
        input_model=None,
        output_model=Empty,
        annotations=ToolAnnotations(),
        run=run,
    )


@pytest.fixture
def store() -> Iterator[OfferStore]:
    s = create_offer_store(":memory:")
    s.upsert(make_offer())
    yield s
    s.close()


@pytest.fixture
def logs() -> list[str]:
    return []


@asynccontextmanager
async def connect(store: OfferStore, logs: list[str]) -> AsyncIterator[Client]:
    tools = [search_jobs_tool(create_job_search(store)), get_job_tool(create_get_job(store)), failing_tool()]
    async with Client(create_mcp_server("test", "0.0.0", tools, logs.append)) as client:
        yield client


def text(result: Any) -> str:
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


async def test_lists_tools_with_flat_camel_case_schemas(store: OfferStore, logs: list[str]) -> None:
    async with connect(store, logs) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert list(tools) == ["search_jobs", "get_job", "broken"]

        search = tools["search_jobs"]
        assert search.annotations is not None
        assert search.annotations.read_only_hint
        properties = search.input_schema["properties"]
        assert list(properties) == [
            "keyword",
            "seniority",
            "remote",
            "city",
            "contractType",
            "minSalary",
            "limit",
            "offset",
        ]
        assert properties["keyword"]["type"] == "string"  # no "or null" for optional inputs
        assert properties["limit"] == {
            "type": "integer",
            "minimum": 1,
            "maximum": 50,
            "default": 20,
            "description": "Page size",
        }
        for tool in tools.values():
            schemas = json.dumps([tool.input_schema, tool.output_schema])
            assert "$ref" not in schemas
            assert "$defs" not in schemas


async def test_search_jobs_returns_json_text_and_structured_content(store: OfferStore, logs: list[str]) -> None:
    async with connect(store, logs) as client:
        result = await client.call_tool("search_jobs", {"keyword": "react", "seniority": "junior"})

        assert not result.is_error
        assert result.structured_content["total"] == 1
        assert result.structured_content["jobs"][0]["workModes"] == ["hybrid"]
        assert json.loads(text(result)) == result.structured_content
        assert "description" not in result.structured_content["jobs"][0]


async def test_get_job_returns_the_description(store: OfferStore, logs: list[str]) -> None:
    async with connect(store, logs) as client:
        result = await client.call_tool("get_job", {"id": 495509})
        assert not result.is_error
        assert result.structured_content["description"] == "Build ads."


async def test_unknown_offer_is_a_readable_tool_error(store: OfferStore, logs: list[str]) -> None:
    async with connect(store, logs) as client:
        result = await client.call_tool("get_job", {"id": 12345})
        assert result.is_error
        assert text(result) == "Offer 12345 not found: it may have expired or not been synced yet."


async def test_invalid_arguments_are_a_readable_tool_error(store: OfferStore, logs: list[str]) -> None:
    async with connect(store, logs) as client:
        result = await client.call_tool("search_jobs", {"limit": 99})
        assert result.is_error
        assert text(result).startswith("Invalid arguments for search_jobs:\n✖ ")
        assert "→ at limit" in text(result)


@pytest.mark.parametrize(
    "arguments",
    [
        {"limit": "5"},
        {"remote": "true"},
        {"remote": 1},
        {"seniority": "Junior"},
        {"keyword": None},
        {"minSalary": None},
        {"minSalary": 2**53},
        {"offset": 2**53},
        {"limit": 5.5},
    ],
)
async def test_arguments_are_checked_as_strictly_as_in_the_node_version(
    store: OfferStore, logs: list[str], arguments: dict[str, Any]
) -> None:
    async with connect(store, logs) as client:
        result = await client.call_tool("search_jobs", arguments)
        assert result.is_error, arguments


async def test_whole_floats_are_accepted_as_integers_like_in_javascript(store: OfferStore, logs: list[str]) -> None:
    async with connect(store, logs) as client:
        search = await client.call_tool("search_jobs", {"limit": 5.0, "offset": 0.0})
        job = await client.call_tool("get_job", {"id": 495509.0})
        assert not search.is_error
        assert search.structured_content["total"] == 1
        assert not job.is_error


async def test_unknown_tool_gets_the_same_error_result_as_in_the_node_version(
    store: OfferStore, logs: list[str]
) -> None:
    async with connect(store, logs) as client:
        result = await client.call_tool("no_such_tool", {})
        assert result.is_error
        assert text(result) == "MCP error -32602: Tool no_such_tool not found"


async def test_unexpected_errors_are_logged_and_reported(store: OfferStore, logs: list[str]) -> None:
    async with connect(store, logs) as client:
        result = await client.call_tool("broken", {})
        assert result.is_error
        assert text(result) == "broken failed: boom"
        assert logs[0].startswith("broken failed: Traceback")


async def test_mcp_app_resource_and_tool_meta(store: OfferStore, logs: list[str]) -> None:
    from mcp.types import TextResourceContents

    from jobnow.ui.offers_app import OFFERS_APP_MIME_TYPE, OFFERS_APP_URI

    async with connect(store, logs) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert tools["search_jobs"].meta == {
            "ui": {"resourceUri": OFFERS_APP_URI},
            "ui/resourceUri": OFFERS_APP_URI,
        }

        listed = await client.list_resources()
        app_res = next((r for r in listed.resources if r.uri == OFFERS_APP_URI), None)
        assert app_res is not None
        assert app_res.mime_type == OFFERS_APP_MIME_TYPE
        assert app_res.meta == {
            "ui": {
                "prefersBorder": False,
                "csp": {"connectDomains": [], "resourceDomains": []},
            }
        }

        read = await client.read_resource(OFFERS_APP_URI)
        assert len(read.contents) == 1
        content = read.contents[0]
        assert isinstance(content, TextResourceContents)
        assert content.mime_type == OFFERS_APP_MIME_TYPE
        assert "<!doctype html>" in content.text
        assert "ui/initialize" in content.text
