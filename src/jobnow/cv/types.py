from pydantic import Field

from jobnow.jobs.types import DatabaseStatus, JobSummary, Keyword, SearchJobsParams
from jobnow.model import JsNumber, Model, Omittable


class MatchJobsParams(SearchJobsParams):
    """Input of match_jobs: the search_jobs filters."""

    keyword: Omittable[Keyword] = Field(
        default=None,
        description=(
            "Whole words matched in title, company, technologies, roles and categories, e.g. 'React', 'node.js'. "
            "All words must match. Omit to rank all offers that pass the other filters."
        ),
    )
    include_applied: bool = Field(
        default=False,
        description="true = also offers the user already applied to (list_applications); by default they are left out",
    )


class SkillMatch(Model):
    score: JsNumber = Field(description="Share of the offer's technologies that are in the profile's skills, 0–1")
    matched: list[str] = Field(description="Offer technologies the profile has")
    missing: list[str] = Field(description="Offer technologies the profile lacks")


class MatchedJob(JobSummary):
    match: SkillMatch


class MatchJobsResult(Model):
    jobs: list[MatchedJob] = Field(description="Best match first (score, then matched count, then newest)")
    shown: int
    offset: int
    total: int = Field(
        description="All offers that pass the filters, without applied ones unless includeApplied (use offset to page)"
    )
    database: DatabaseStatus


class RenderCvResult(Model):
    pdf_path: str
    html_path: str = Field(description="Same CV as HTML, for a quick look in a browser")
    fits_one_page: bool = Field(description="false = longer than one A4 page: shorten it and call render_cv again")
    page_fill: JsNumber = Field(description="Content height / one A4 page, e.g. 1.12 = 12% too long")
    hint: str | None = None
