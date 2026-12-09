from typing import Annotated, Literal, get_args

from pydantic import Field, StringConstraints

from jobnow.jobs.offer import Salary
from jobnow.model import MAX_SAFE_INTEGER, Model, Omittable, PositiveSafeInt

Seniority = Literal["intern", "junior", "mid", "senior", "lead", "c_level"]
"""Seniority values used by czyjesteldorado.pl ("lead" = Lead / Manager, "c_level" = C-Level)."""
SENIORITY_LEVELS: tuple[str, ...] = get_args(Seniority)

ContractType = Literal["b2b", "employment_contract", "mandate_contract", "internship", "agency_contract"]
"""Contract types used by czyjesteldorado.pl."""

KEYWORD_MAX_LENGTH = 100
CITY_MAX_LENGTH = 50
DEFAULT_LIMIT = 20
MAX_LIMIT = 50

Keyword = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=KEYWORD_MAX_LENGTH)]
City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CITY_MAX_LENGTH)]


class SearchJobsParams(Model):
    """Input of search_jobs."""

    keyword: Omittable[Keyword] = Field(
        default=None,
        description="Whole words matched in title, company, technologies, roles and categories, e.g. 'TypeScript', "
        "'React Native', 'node.js'. All words must match. Omit to list newest offers.",
    )
    seniority: Omittable[Seniority] = Field(default=None, description="Seniority level")
    remote: Omittable[bool] = Field(
        default=None, description="true = offers that allow remote work, false = hybrid/office only"
    )
    city: Omittable[City] = Field(
        default=None,
        description="City name in Polish, e.g. 'Warszawa', 'Kraków', 'Wrocław'. Case and Polish letters do not matter.",
    )
    contract_type: Omittable[ContractType] = Field(
        default=None,
        description="employment_contract = umowa o pracę, mandate_contract = umowa zlecenie, "
        "internship = staż, agency_contract = umowa agencyjna",
    )
    min_salary: Omittable[PositiveSafeInt] = Field(
        default=None,
        description="Minimum monthly salary in PLN. The LOWER end of the offer's salary range must reach it "
        "(for contractType, if given). Hourly rates count x160, daily x20, yearly /12. "
        "Offers without a PLN salary are excluded.",
    )
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description="Page size")
    offset: int = Field(default=0, ge=0, le=MAX_SAFE_INTEGER, description="Skip this many results (pagination)")


class JobSummary(Model):
    """Short job offer returned by search_jobs (no description, to keep results small)."""

    id: int
    title: str
    company: str
    seniority: str | None
    salaries: list[Salary] = Field(description="One entry per contract type; empty = salary not disclosed")
    keywords: list[str] = Field(description="Technologies")
    work_modes: list[str] = Field(description="remote / hybrid / office")
    contract_types: list[str]
    cities: list[str]
    posted_at: str | None
    url: str
    source: str | None = Field(description="Job board the offer comes from")


class GetJobParams(Model):
    """Input of get_job."""

    id: PositiveSafeInt = Field(description="Offer id from search_jobs results")


class JobDetails(JobSummary):
    """Full job offer returned by get_job."""

    workload_types: list[str] = Field(description="full_time / part_time")
    categories: list[str]
    description: str | None = Field(
        description="Markdown sections: summary, about, responsibilities, requirements, benefits"
    )


class DatabaseStatus(Model):
    offers: int = Field(description="Offers in the local copy")
    sitemap_offers: int | None = Field(
        description="Offers listed by the source at the last sync; more than `offers` = first sync still running"
    )
    last_sitemap_at: str | None = Field(
        description="When the offer list was last read from the source; "
        "offers published later are not in the database yet"
    )
    last_sync_at: str | None = Field(
        description="When the database last caught up with the whole source; null = initial sync still running"
    )


class SearchJobsResult(Model):
    jobs: list[JobSummary]
    shown: int
    offset: int
    total: int = Field(description="All matching offers (use offset to page)")
    database: DatabaseStatus
