"""Self-contained SEP-1865 MCP App resource for interactive job offer lists."""

import os
from pathlib import Path
from typing import Any

from jobnow.errors import UserError

OFFERS_APP_URI = "ui://jobnow/offers-list.html"
OFFERS_APP_MIME_TYPE = "text/html;profile=mcp-app"
OFFERS_APP_RESOURCE_META: dict[str, Any] = {
    "ui": {
        "prefersBorder": False,
        "csp": {"connectDomains": [], "resourceDomains": []},
    }
}
OFFERS_APP_TOOL_META: dict[str, Any] = {
    "ui": {"resourceUri": OFFERS_APP_URI},
    "ui/resourceUri": OFFERS_APP_URI,
}

_DEFAULT_HTML_PATH = Path(__file__).with_name("offers_app.html")


def load_offers_app_html() -> str:
    """Read the self-contained MCP App HTML bundle (optional JOBNOW_APP_HTML env override)."""
    override = os.environ.get("JOBNOW_APP_HTML", "").strip()
    target = Path(override) if override else _DEFAULT_HTML_PATH
    try:
        return target.read_text(encoding="utf-8")
    except OSError as error:
        raise UserError(f"MCP App HTML bundle could not be loaded from {target}: {error}") from error
