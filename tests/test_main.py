"""The real server process over stdio, as an MCP client starts it."""

import sys
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

from tests.helpers import ROOT

TOOLS = ["search_jobs", "get_job", "match_jobs", "get_profile", "render_cv", "mark_applied", "list_applications"]


async def test_starts_over_stdio_with_all_seven_tools(tmp_path: Path) -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "jobnow.main"],
        env={
            "SYNC_ENABLED": "false",  # no requests to Eldorado from tests
            "DB_PATH": str(tmp_path / "jobnow.sqlite"),
            "PROFILE_PATH": str(ROOT / "profile.example.json"),
            "APPLICATIONS_PATH": str(tmp_path / "applications.json"),
        },
    )
    async with Client(server) as client:
        assert [tool.name for tool in (await client.list_tools()).tools] == TOOLS
        search = await client.call_tool("search_jobs", {})
        profile = await client.call_tool("get_profile", {})

    assert search.structured_content["total"] == 0
    assert profile.structured_content["basics"]["name"] == "Jan Kowalski"
    assert (tmp_path / "jobnow.sqlite").exists()
