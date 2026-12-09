import json
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Final, Literal
from urllib.parse import urlparse

from pydantic import BeforeValidator, Field, ValidationError

from jobnow.jobs.offer import Amount, Offer, Salary
from jobnow.model import Model
from jobnow.sources.eldorado.sitemap import SitemapEntry
from jobnow.util.js_json import parse_json
from jobnow.util.time import iso_timestamp, utc_now

# ---------- 1. Embedded Next.js data (primary, full details) ----------

FLIGHT_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
JOB_MARKER: Final = '"job":{"id":'
TEXT_REFERENCE_RE = re.compile(r"\$([0-9a-f]+)")
"""Used with fullmatch ("$1a" yes, "$1a\\n" no, like the JavaScript regex)."""


def _none_to_list(value: Any) -> Any:
    return [] if value is None else value


StringList = Annotated[list[str], BeforeValidator(_none_to_list)]
"""A list the source may send as null or leave out: both become []."""


class PageCompany(Model):
    name: str


class PageSalary(Model):
    contract_type: str | None = None
    period: str | None = None
    currency: str | None = None
    min: Amount | None = None
    max: Amount | None = None
    is_estimated: bool | None = None


class PageDescription(Model):
    summary: str | None = None
    about: str | None = None
    responsibilities: str | None = None
    requirements: str | None = None
    benefits: str | None = None
    other: str | None = None


class PageJob(Model):
    """Offer object embedded in the page (observed 2026-12-07). Only the fields we use."""

    id: int
    title: str
    company: PageCompany
    seniority: str | None = None
    work_modes: StringList = Field(default_factory=list)
    workload_types: StringList = Field(default_factory=list)
    contract_types: StringList = Field(default_factory=list)
    cities: StringList = Field(default_factory=list)
    roles: StringList = Field(default_factory=list)
    categories: StringList = Field(default_factory=list)
    keywords: StringList = Field(default_factory=list)
    salary: Annotated[list[PageSalary], BeforeValidator(_none_to_list)] = Field(default_factory=list)
    posted_at: Amount | None = Field(default=None, description="unix seconds")
    is_expired: bool
    source: str | None = None
    description: PageDescription | None = None


DESCRIPTION_SECTIONS: Final[tuple[tuple[str, str | None], ...]] = (
    ("summary", None),
    ("about", "About"),
    ("responsibilities", "Responsibilities"),
    ("requirements", "Requirements"),
    ("benefits", "Benefits"),
    ("other", "Other"),
)


def extract_flight_payload(html: str) -> str:
    """Joins Next.js flight chunks (self.__next_f.push([1,"..."])) into one decoded string."""
    parts: list[str] = []
    for match in FLIGHT_CHUNK_RE.finditer(html):
        try:
            decoded = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(decoded, str):
            parts.append(decoded)
    return "".join(parts)


def slice_balanced_object(text: str, start: int) -> str | None:
    """Returns the JSON object text that starts at `start` (which must point at "{")."""
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        c = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
            continue
        if c == '"':
            in_string = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def utf8_length(char: str) -> int:
    code_point = ord(char)
    return 1 if code_point < 0x80 else 2 if code_point < 0x800 else 3 if code_point < 0x10000 else 4


_FLIGHT_TEXT_HEADER_RE = re.compile(r"([0-9a-zA-Z_-]+):T([0-9a-f]+),")


def _index_flight_text_rows(payload: str) -> dict[str, str]:
    """Walk RSC flight rows sequentially so byte-framed :T rows without trailing newlines are never missed."""
    rows: dict[str, str] = {}
    pos = 0
    length = len(payload)
    while pos < length:
        if payload[pos] == "\n":
            pos += 1
            continue
        header = _FLIGHT_TEXT_HEADER_RE.match(payload, pos)
        if header is not None:
            row_id = header.group(1)
            byte_length = int(header.group(2), 16)
            start = end = header.end()
            consumed = 0
            while consumed < byte_length and end < length:
                consumed += utf8_length(payload[end])
                end += 1
            rows.setdefault(row_id, payload[start:end])
            pos = end
            continue
        next_nl = payload.find("\n", pos)
        if next_nl == -1:
            break
        pos = next_nl + 1
    return rows


def flight_text_row(payload: str, row_id: str) -> str | None:
    """Text row `<id>:T<hex UTF-8 byte length>,<text>` of the flight payload."""
    indexed = _index_flight_text_rows(payload).get(row_id)
    if indexed is not None:
        return indexed
    header = re.search(rf"(?:^|\n){re.escape(row_id)}:T([0-9a-f]+),", payload)
    if header is None:
        return None
    byte_length = int(header.group(1), 16)
    start = end = header.end()
    consumed = 0
    while consumed < byte_length and end < len(payload):
        consumed += utf8_length(payload[end])
        end += 1
    return payload[start:end]


def resolve_flight_string(payload: str, value: str | None) -> str | None:
    """Long strings arrive as separate text rows, referenced as "$<row id>"; "$$" escapes a literal "$".

    Anything else starting with "$" is not text, so it becomes None instead of leaking into the offer.
    """
    if value is None or not value.startswith("$"):
        return value
    if value.startswith("$$"):
        return value[1:]
    reference = TEXT_REFERENCE_RE.fullmatch(value)
    return flight_text_row(payload, reference.group(1)) if reference else None


def extract_page_job(html: str) -> PageJob | None:
    """Finds the embedded `"job":{...}` object. Returns None when absent or malformed."""
    payload = extract_flight_payload(html)
    marker = payload.find(JOB_MARKER)
    if marker == -1:
        return None
    object_text = slice_balanced_object(payload, payload.index("{", marker))
    if object_text is None:
        return None
    try:
        job = PageJob.model_validate(parse_json(object_text), strict=True)  # strict like zod: no "7" for 7
    except (json.JSONDecodeError, ValidationError):
        return None
    if job.description is None:
        return job
    resolved = {key: resolve_flight_string(payload, getattr(job.description, key)) for key, _ in DESCRIPTION_SECTIONS}
    return job.model_copy(update={"description": PageDescription(**resolved)})


def join_description(description: PageDescription | None) -> str | None:
    if description is None:
        return None
    parts: list[str] = []
    for key, heading in DESCRIPTION_SECTIONS:
        text = (getattr(description, key) or "").strip()
        if text:
            parts.append(f"## {heading}\n{text}" if heading else text)
    return "\n\n".join(parts) if parts else None


# ---------- 2. JSON-LD JobPosting (fallback, fewer fields) ----------

JSON_LD_RE = re.compile(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', re.DOTALL)


class LdOrganization(Model):
    name: str


class LdAddress(Model):
    address_locality: str | None = None


class LdLocation(Model):
    address: LdAddress


class LdSalaryValue(Model):
    unit_text: str | None = None
    min_value: Amount | None = None
    max_value: Amount | None = None


class LdSalary(Model):
    currency: str | None = None
    value: LdSalaryValue


class JsonLdJobPosting(Model):
    type: Literal["JobPosting"] = Field(alias="@type")
    title: str
    description: str | None = None
    date_posted: str | None = None
    hiring_organization: LdOrganization
    job_location: list[LdLocation] | None = None
    employment_type: str | list[str] | None = None
    base_salary: LdSalary | None = None


def extract_json_ld_job_posting(html: str) -> JsonLdJobPosting | None:
    for match in JSON_LD_RE.finditer(html):
        try:
            return JsonLdJobPosting.model_validate(parse_json(match.group(1)), strict=True)
        except (json.JSONDecodeError, ValidationError):
            continue
    return None


# ---------- 3. Mapping to our Offer ----------


def slug_from_url(url: str) -> str:
    return urlparse(url).path.split("/")[-1]


def lower(value: str | None) -> str | None:
    return value.lower() if value else None


def _safe_epoch_iso(epoch_seconds: float | None) -> str | None:
    if epoch_seconds is None:
        return None
    try:
        return iso_timestamp(datetime.fromtimestamp(epoch_seconds, UTC))
    except (OSError, OverflowError, ValueError):
        return None


def from_page_job(job: PageJob, entry: SitemapEntry, fetched_at: str) -> Offer:
    salaries = [
        Salary(
            contract_type=s.contract_type,
            period=lower(s.period),
            currency=s.currency,
            min=s.min,
            max=s.max,
            is_estimated=s.is_estimated or False,
        )
        for s in job.salary
        if s.min is not None or s.max is not None  # entries without numbers = salary not disclosed
    ]
    return Offer(
        id=job.id,
        slug=slug_from_url(entry.url),
        url=entry.url,
        title=job.title,
        company=job.company.name,
        seniority=job.seniority,
        work_modes=job.work_modes,
        workload_types=job.workload_types,
        contract_types=job.contract_types,
        cities=job.cities,
        keywords=job.keywords,
        roles=job.roles,
        categories=job.categories,
        salaries=salaries,
        posted_at=_safe_epoch_iso(job.posted_at),
        is_expired=job.is_expired,
        source=job.source,
        description=join_description(job.description),
        details_source="page_data",
        sitemap_lastmod=entry.lastmod,
        fetched_at=fetched_at,
    )


def from_json_ld(ld: JsonLdJobPosting, entry: SitemapEntry, fetched_at: str) -> Offer:
    raw = ld.employment_type
    employment = [] if raw is None else [raw] if isinstance(raw, str) else raw
    salary = ld.base_salary
    return Offer(
        id=entry.id,
        slug=slug_from_url(entry.url),
        url=entry.url,
        title=ld.title,
        company=ld.hiring_organization.name,
        seniority=None,
        work_modes=[],
        workload_types=[e.lower() for e in employment],
        contract_types=[],
        cities=[loc.address.address_locality for loc in ld.job_location or [] if loc.address.address_locality],
        keywords=[],
        roles=[],
        categories=[],
        salaries=(
            [
                Salary(
                    contract_type=None,
                    period=lower(salary.value.unit_text),
                    currency=salary.currency,
                    min=salary.value.min_value,
                    max=salary.value.max_value,
                    is_estimated=False,
                )
            ]
            if salary and (salary.value.min_value is not None or salary.value.max_value is not None)
            else []
        ),
        posted_at=ld.date_posted,
        is_expired=False,
        source=None,
        description=ld.description,
        details_source="json_ld",
        sitemap_lastmod=entry.lastmod,
        fetched_at=fetched_at,
    )


def parse_offer_page(html: str, entry: SitemapEntry, now: datetime | None = None) -> Offer:
    """Parses an offer page: embedded page data first, JSON-LD as fallback.

    Raises when neither is usable or the page belongs to a different offer.
    """
    fetched_at = iso_timestamp(now or utc_now())
    job = extract_page_job(html)
    if job is not None:
        if job.id != entry.id:
            raise ValueError(f"Offer page id {job.id} != sitemap id {entry.id}")
        return from_page_job(job, entry, fetched_at)
    ld = extract_json_ld_job_posting(html)
    if ld is not None:
        return from_json_ld(ld, entry, fetched_at)
    raise ValueError(f"No offer data found on {entry.url}")
