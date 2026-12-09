from typing import Any

from mcp.types import ToolAnnotations

from jobnow.cv.match_jobs import MatchJobs
from jobnow.cv.profile import Profile, ReadProfile
from jobnow.cv.render_cv import RenderCv
from jobnow.cv.tailored import TailoredCv
from jobnow.cv.types import MatchJobsParams, MatchJobsResult, RenderCvResult
from jobnow.model import Model
from jobnow.tools.jobs import READ_ONLY
from jobnow.tools.registry import ToolSpec, parse_input
from jobnow.ui.offers_app import OFFERS_APP_TOOL_META


def match_jobs_tool(match_jobs: MatchJobs, read_profile: ReadProfile) -> ToolSpec:
    async def run(arguments: dict[str, Any]) -> Model:
        params = parse_input(MatchJobsParams, arguments)
        return match_jobs(read_profile(), params)

    return ToolSpec(
        name="match_jobs",
        title="Match IT jobs to the candidate profile",
        description="IT job offers in Poland ranked by how many of their technologies are in the candidate "
        "profile's skills. Same filters as search_jobs. Each result has match.score (0–1), match.matched and "
        "match.missing. Offers the user already applied to (mark_applied) are left out unless includeApplied is true.",
        input_model=MatchJobsParams,
        output_model=MatchJobsResult,
        annotations=READ_ONLY,
        run=run,
        meta=OFFERS_APP_TOOL_META,
    )


def get_profile_tool(read_profile: ReadProfile) -> ToolSpec:
    async def run(_arguments: dict[str, Any]) -> Model:
        return read_profile()

    return ToolSpec(
        name="get_profile",
        title="Get candidate profile",
        description="The candidate's profile: contact details, summary, skills, experience, projects, education "
        "and languages. It is the only source of facts for a CV: a tailored CV may select, reorder and rephrase "
        "it, never add to it.",
        input_model=None,
        output_model=Profile,
        annotations=READ_ONLY,
        run=run,
    )


def render_cv_tool(render_cv: RenderCv, read_profile: ReadProfile) -> ToolSpec:
    async def run(arguments: dict[str, Any]) -> Model:
        cv = parse_input(TailoredCv, arguments)
        return await render_cv(read_profile(), cv)

    return ToolSpec(
        name="render_cv",
        title="Render a tailored CV to PDF",
        description="Makes a one-page PDF CV for one job offer from the candidate profile (get_profile) and the "
        "content you tailored to the offer (get_job). Checked rules: skills must come from the profile, in groups; "
        "experience lists every profile job by id; projects are profile projects by id; each item has 1 to N "
        "highlights, N = that item's highlights in the profile; the summary has at most 80 words; no buzzwords "
        "(passionate, results-driven, skutecznie...); every number must appear in the profile. Rephrase highlights "
        "for the offer, result first, using the offer's names for the same technologies, but never add facts, "
        "numbers or technologies. Name, contact, companies, dates, education and languages are taken from the "
        "profile. If fitsOnePage is false, shorten and call again.",
        input_model=TailoredCv,
        output_model=RenderCvResult,
        annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False),
        run=run,
    )
