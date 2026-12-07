"""MCP server on stdio: wires the modules together and runs until the client closes stdin."""

import asyncio
import contextlib
import io
import sys

from mcp.server.stdio import stdio_server

from jobnow.applications.application_store import create_application_store
from jobnow.config import Config, load_config
from jobnow.db.offer_store import create_offer_store
from jobnow.http.fetch_text import create_fetch_text, create_http_client
from jobnow.tools.catalog import all_tools
from jobnow.tools.registry import create_mcp_server
from jobnow.util.log import create_log
from jobnow.wiring import create_services, start_sync


async def serve(config: Config) -> None:
    log = create_log(config.name)
    store = create_offer_store(config.db_path)
    applications = create_application_store(config.applications_path)
    http_client = create_http_client(config.user_agent, config.request_timeout_ms)
    sync_loop = (
        start_sync(config, store, create_fetch_text(http_client, config.request_timeout_ms))
        if config.sync.enabled
        else None
    )
    tools = all_tools(create_services(config, store, applications))
    server = create_mcp_server(config.name, config.version, tools, log)
    try:
        async with stdio_server() as (read_stream, write_stream):
            log(f"v{config.version} running on stdio (db: {config.db_path}, sync: {'on' if sync_loop else 'off'})")
            await server.run(read_stream, write_stream, server.create_initialization_options())
    finally:
        if sync_loop is not None:
            await sync_loop.stop()
        await http_client.aclose()
        store.close()


def main() -> None:
    # Logs go to stderr; Polish letters must not crash it on a Windows code page.
    if isinstance(sys.stderr, io.TextIOWrapper):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve(load_config()))


if __name__ == "__main__":
    main()
