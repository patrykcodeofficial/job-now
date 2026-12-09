from typing import Any

from mcp.types import ToolAnnotations

from jobnow.errors import NotFoundError
from jobnow.jobs.get_job import GetJob
from jobnow.jobs.search import SearchJobs
from jobnow.jobs.types import GetJobParams, JobDetails, SearchJobsParams, SearchJobsResult
from jobnow.model import Model
from jobnow.tools.registry import ToolSpec, parse_input
from jobnow.ui.offers_app import OFFERS_APP_TOOL_META

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def search_jobs_tool(search_jobs: SearchJobs) -> ToolSpec:
    async def run(arguments: dict[str, Any]) -> Model:
        return search_jobs(parse_input(SearchJobsParams, arguments))

    return ToolSpec(
        name="search_jobs",
        title="Search IT jobs in Poland",
        description="Search IT job offers in Poland aggregated from multiple job boards",
        input_model=SearchJobsParams,
        output_model=SearchJobsResult,
        annotations=READ_ONLY,
        run=run,
        meta=OFFERS_APP_TOOL_META,
    )


def get_job_tool(get_job: GetJob) -> ToolSpec:
    async def run(arguments: dict[str, Any]) -> Model:
        offer_id = parse_input(GetJobParams, arguments).id
        job = get_job(offer_id)
        if job is None:
            raise NotFoundError(f"Offer {offer_id} not found: it may have expired or not been synced yet.")
        return job

    return ToolSpec(
        name="get_job",
        title="Get IT job offer details",
        description="Full details of one job offer by id from search_jobs, including the description with "
        "requirements, responsibilities and benefits.",
        input_model=GetJobParams,
        output_model=JobDetails,
        annotations=READ_ONLY,
        run=run,
    )
