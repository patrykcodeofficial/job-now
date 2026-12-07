from typing import Any

from mcp.types import ToolAnnotations

from jobnow.applications.application_store import ApplicationStore
from jobnow.applications.mark_applied import MarkApplied
from jobnow.applications.types import ListApplicationsResult, MarkAppliedParams, MarkAppliedResult
from jobnow.model import Model
from jobnow.tools.jobs import READ_ONLY
from jobnow.tools.registry import ToolSpec, parse_input


def mark_applied_tool(mark_applied: MarkApplied) -> ToolSpec:
    async def run(arguments: dict[str, Any]) -> Model:
        return mark_applied(parse_input(MarkAppliedParams, arguments).offer_id)

    return ToolSpec(
        name="mark_applied",
        title="Mark a job offer as applied",
        description="Records that the user applied to an offer, so match_jobs stops suggesting it. "
        "Call it only after the user confirms the application was actually sent: generating a CV with render_cv "
        "is not sending. Saves the offer's title, company and URL with today's date. If the offer is already "
        "marked, returns the saved entry and changes nothing.",
        input_model=MarkAppliedParams,
        output_model=MarkAppliedResult,
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
        run=run,
    )


def list_applications_tool(applications: ApplicationStore) -> ToolSpec:
    async def run(_arguments: dict[str, Any]) -> Model:
        entries = applications.list_all()
        return ListApplicationsResult(applications=entries, total=len(entries))

    return ToolSpec(
        name="list_applications",
        title="List job applications",
        description="Offers the user applied to (saved with mark_applied), newest first: offer id, title, company, "
        "URL and the date. match_jobs leaves these offers out unless includeApplied is true.",
        input_model=None,
        output_model=ListApplicationsResult,
        annotations=READ_ONLY,
        run=run,
    )
