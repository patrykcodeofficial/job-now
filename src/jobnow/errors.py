class UserError(Exception):
    """A problem the user or the AI client can fix (bad input, missing profile, rule break).

    MCP tools return its message as a tool error without logging it; the REST API answers 400.
    """


class NotFoundError(UserError):
    """The requested offer does not exist (REST API: 404)."""
