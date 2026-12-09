from typing import Literal

from pydantic import Field

from jobnow.model import Model

Amount = int | float
"""Salary amounts keep the source's numbers as they are (15000 stays 15000, not 15000.0)."""


class Salary(Model):
    """One salary range for one contract type."""

    contract_type: str | None
    period: str | None = Field(description="hour / day / month / year")
    currency: str | None
    min: Amount | None
    max: Amount | None
    is_estimated: bool = Field(description="true = estimated by Eldorado, not given by the employer")


class Offer(Model):
    """Full offer as stored in the database."""

    id: int
    slug: str
    url: str
    title: str
    company: str
    seniority: str | None
    work_modes: list[str]
    workload_types: list[str]
    contract_types: list[str]
    cities: list[str]
    keywords: list[str]
    roles: list[str]
    categories: list[str]
    salaries: list[Salary]
    posted_at: str | None = Field(description="ISO 8601")
    is_expired: bool
    source: str | None = Field(description="Original job board, e.g. justjoin.it")
    description: str | None
    details_source: Literal["page_data", "json_ld"] = Field(description="Where details were parsed from")
    sitemap_lastmod: str | None
    fetched_at: str
