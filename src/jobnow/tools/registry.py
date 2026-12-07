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
from jobnow.util.log import Log

EMPTY_INPUT_SCHEMA: dict[str, Any] = {"type": "object", "properties": {}}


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


def to_tool(spec: ToolSpec) -> types.Tool:
    return types.Tool(
        name=spec.name,
        title=spec.title,
        description=spec.description,
        input_schema=tool_schema(spec.input_model, "input") if spec.input_model else EMPTY_INPUT_SCHEMA,
        output_schema=tool_schema(spec.output_model, "output"),
        annotations=spec.annotations,
    )


def error_result(message: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=message)], is_error=True)


def create_mcp_server(name: str, version: str, specs: Sequence[ToolSpec], log: Log) -> Server[Any]:
    """MCP server with the given tools.

    Success: JSON text for the model + structured content matching the tool's output schema.
    Errors become a tool result with isError and the message, so the model can react (e.g. try
    another id): UserError and invalid arguments as they are, anything else as "<tool> failed: ..."
    and logged to stderr. An unknown tool name is a protocol error.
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
            raise MCPError(types.INVALID_PARAMS, f"Tool {params.name} not found")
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

    return Server(name, version=version, on_list_tools=list_tools, on_call_tool=call_tool)
