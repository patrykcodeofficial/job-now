from typing import Any, Literal

from jobnow.model import Model


def tool_schema(model: type[Model], mode: Literal["input", "output"]) -> dict[str, Any]:
    """JSON Schema of a model for an MCP tool: camelCase names, no $refs, no generated titles.

    Some clients (e.g. Gemini in Antigravity) do not follow "$ref". Inputs also drop the
    "or null" that Pydantic adds to optional fields: the client simply leaves those fields out.
    Class docstrings are notes for developers, not for the model: only field descriptions are kept.
    """
    schema = model.model_json_schema(by_alias=True, mode="validation")
    definitions: dict[str, Any] = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, list):
            return [resolve(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = resolve(definitions[node["$ref"].rsplit("/", 1)[-1]])
            target.pop("description", None)  # the class docstring
            return {**target, **{k: resolve(v) for k, v in node.items() if k != "$ref"}}
        result = {
            key: resolve(value)
            for key, value in node.items()
            if key != "$defs" and not (key == "title" and isinstance(value, str))
        }
        if mode == "input" and "anyOf" in result and result.get("default", ...) is None:
            options = [option for option in result["anyOf"] if option != {"type": "null"}]
            if len(options) == 1:
                rest = {k: v for k, v in result.items() if k not in ("anyOf", "default")}
                return {**options[0], **rest}
        return result

    resolved: dict[str, Any] = resolve(schema)
    resolved.pop("description", None)  # the class docstring
    return resolved
