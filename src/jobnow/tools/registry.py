import asyncio
import traceback
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

import mcp.types as types
from mcp.server import Server, ServerRequestContext
from mcp.shared.exceptions import MCPError
from pydantic import ValidationError

from jobnow.db.offer_store import to_json
from jobnow.errors import UserError
from jobnow.model import Model, format_validation_error
from jobnow.tools.schema import tool_schema
from jobnow.ui.offers_app import (
    OFFERS_APP_MIME_TYPE,
    OFFERS_APP_RESOURCE_META,
    OFFERS_APP_URI,
    load_offers_app_html,
)
from jobnow.util.log import Log

EMPTY_INPUT_SCHEMA: dict[str, Any] = {"type": "object", "properties": {}}


def integral_floats_to_int(value: Any) -> Any:
    """5.0 -> 5, also inside lists and objects. JavaScript has one number type, so the Node version
    cannot tell 5.0 from 5 and accepts both where an integer is expected."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [integral_floats_to_int(item) for item in value]
    if isinstance(value, dict):
        return {key: integral_floats_to_int(item) for key, item in value.items()}
    return value


def parse_input[M: Model](model: type[M], arguments: dict[str, Any]) -> M:
    """Tool arguments checked as strictly as zod does: no "5" for 5, no "true" or 1 for true."""
    return model.model_validate(integral_floats_to_int(arguments), strict=True)


@dataclass(frozen=True)
class ToolSpec:
    """One MCP tool: what the client sees, plus the function that runs it."""

    name: str
    title: str
    description: str
    input_model: type[Model] | None
    output_model: type[Model]
    annotations: types.ToolAnnotations
    run: Callable[[dict[str, Any]], Awaitable[Model]]
    """Validates its own arguments. Raises UserError for problems the client should fix."""
    meta: dict[str, Any] | None = None


def to_tool(spec: ToolSpec) -> types.Tool:
    return types.Tool(
        name=spec.name,
        title=spec.title,
        description=spec.description,
        input_schema=tool_schema(spec.input_model, "input") if spec.input_model else EMPTY_INPUT_SCHEMA,
        output_schema=tool_schema(spec.output_model, "output"),
        annotations=spec.annotations,
        meta=spec.meta,
    )


def error_result(message: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=message)], is_error=True)


def create_mcp_server(name: str, version: str, specs: Sequence[ToolSpec], log: Log) -> Server[Any]:
    """MCP server with the given tools.

    Success: JSON text for the model + structured content matching the tool's output schema.
    Errors become a tool result with isError and the message, so the model can react (e.g. try
    another id): UserError and invalid arguments as they are, anything else as "<tool> failed: ..."
    and logged to stderr. An unknown tool name gets the same error result as in the Node version.
    """
    tools = [to_tool(spec) for spec in specs]
    by_name = {spec.name: spec for spec in specs}

    async def list_tools(
        _ctx: ServerRequestContext[Any], _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def call_tool(_ctx: ServerRequestContext[Any], params: types.CallToolRequestParams) -> types.CallToolResult:
        spec = by_name.get(params.name)
        if spec is None:
            return error_result(f"MCP error {types.INVALID_PARAMS}: Tool {params.name} not found")
        try:
            result = await spec.run(params.arguments or {})
        except ValidationError as error:
            return error_result(f"Invalid arguments for {spec.name}:\n{format_validation_error(error)}")
        except UserError as error:
            return error_result(str(error))
        except Exception as error:
            log(f"{spec.name} failed: {''.join(traceback.format_exception(error)).rstrip()}")
            return error_result(f"{spec.name} failed: {error}")
        data: dict[str, Any] = result.model_dump(mode="json")
        return types.CallToolResult(content=[types.TextContent(text=to_json(data))], structured_content=data)

    offers_app_resource = types.Resource(
        name="JobNow Offers",
        title="JobNow Offers",
        uri=OFFERS_APP_URI,
        description="Interactive MCP App card list for search_jobs and match_jobs results.",
        mime_type=OFFERS_APP_MIME_TYPE,
        meta=OFFERS_APP_RESOURCE_META,
    )

    async def list_resources(
        _ctx: ServerRequestContext[Any], _params: types.PaginatedRequestParams | None
    ) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[offers_app_resource])

    async def read_resource(
        _ctx: ServerRequestContext[Any], params: types.ReadResourceRequestParams
    ) -> types.ReadResourceResult:
        if params.uri != OFFERS_APP_URI:
            raise MCPError(types.INVALID_PARAMS, f"Unknown resource URI: {params.uri}")
        html = await asyncio.to_thread(load_offers_app_html)
        return types.ReadResourceResult(
            contents=[
                types.TextResourceContents(
                    uri=OFFERS_APP_URI,
                    mime_type=OFFERS_APP_MIME_TYPE,
                    meta=OFFERS_APP_RESOURCE_META,
                    text=html,
                )
            ]
        )

    return Server(
        name,
        version=version,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_read_resource=read_resource,
    )
