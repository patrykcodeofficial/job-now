"""All MCP tools of the server."""

from jobnow.tools.applications import list_applications_tool, mark_applied_tool
from jobnow.tools.cv import get_profile_tool, match_jobs_tool, render_cv_tool
from jobnow.tools.jobs import get_job_tool, search_jobs_tool
from jobnow.tools.registry import ToolSpec
from jobnow.wiring import Services


def all_tools(services: Services) -> list[ToolSpec]:
    """The 7 MCP tools, with the same names, inputs and outputs as the Node version."""
    return [
        search_jobs_tool(services.search_jobs),
        get_job_tool(services.get_job),
        match_jobs_tool(services.match_jobs, services.read_profile),
        get_profile_tool(services.read_profile),
        render_cv_tool(services.render_cv, services.read_profile),
        mark_applied_tool(services.mark_applied),
        list_applications_tool(services.applications),
    ]
