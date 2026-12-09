import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, AnyHttpUrl, EmailStr, Field, TypeAdapter, ValidationError

from jobnow.errors import UserError
from jobnow.model import Model, NonEmpty, Omittable, format_validation_error
from jobnow.util.js_json import parse_json

YEAR_MONTH_RE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
"""Used with fullmatch: Python's "$" also matches before a final newline and "\\d" also takes non-ASCII digits."""
EXAMPLE_HINT = "Compare it with profile.example.json."
URL_ADAPTER: TypeAdapter[AnyHttpUrl] = TypeAdapter(AnyHttpUrl)


def _year_month(value: str) -> str:
    if not YEAR_MONTH_RE.fullmatch(value):
        raise ValueError("expected YYYY-MM")
    return value


def _url(value: str) -> str:
    URL_ADAPTER.validate_python(value)  # validates only: the text is kept as written (no added "/")
    return value


YearMonth = Annotated[str, AfterValidator(_year_month)]
""""2024-03": month precision is enough for a CV."""
Url = Annotated[str, AfterValidator(_url)]


class Link(Model):
    label: NonEmpty
    url: Url


class Experience(Model):
    """One job. Per-offer CVs reference it by id and may only rephrase its highlights."""

    id: NonEmpty
    role: NonEmpty
    company: NonEmpty
    location: Omittable[NonEmpty] = None
    start: YearMonth
    end: Omittable[YearMonth] = None
    """None = current position."""
    highlights: list[NonEmpty] = Field(min_length=1)
    skills: list[NonEmpty] = Field(default_factory=list)


class Project(Model):
    id: NonEmpty
    name: NonEmpty
    description: NonEmpty
    url: Omittable[Url] = None
    highlights: list[NonEmpty] = Field(default_factory=list)
    skills: list[NonEmpty] = Field(default_factory=list)


class Education(Model):
    institution: NonEmpty
    degree: NonEmpty
    field: Omittable[NonEmpty] = None
    start: YearMonth
    end: Omittable[YearMonth] = None


class Language(Model):
    name: NonEmpty
    level: NonEmpty
    """CEFR level or "native"."""


class Basics(Model):
    name: NonEmpty
    headline: NonEmpty
    email: EmailStr
    phone: Omittable[NonEmpty] = None
    location: Omittable[NonEmpty] = None
    links: list[Link] = Field(default_factory=list)


class Profile(Model):
    """Everything the candidate has actually done: the single source of truth.

    Per-offer CVs select and reorder from it; they never add to it.
    Build it with parse_profile, which also checks that ids are unique.
    """

    basics: Basics
    summary: NonEmpty
    skills: list[NonEmpty] = Field(min_length=1)
    experience: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)


def duplicate_ids(data: object) -> list[str]:
    """Experience and project ids share one namespace: tailored CVs refer to both by id.

    Checked on the raw data, so these problems are listed together with any field errors (like zod does).
    """
    if not isinstance(data, dict):
        return []
    seen: set[str] = set()
    problems: list[str] = []
    for section in ("experience", "projects"):
        items = data.get(section)
        for index, item in enumerate(items if isinstance(items, list) else []):
            item_id = item.get("id") if isinstance(item, dict) else None
            if not isinstance(item_id, str):
                continue
            if item_id in seen:
                problems.append(f'✖ duplicate id "{item_id}"\n  → at {section}[{index}].id')
            seen.add(item_id)
    return problems


def parse_profile(data: object) -> Profile:
    problems: list[str] = []
    profile: Profile | None = None
    try:
        profile = Profile.model_validate(data, strict=True)
    except ValidationError as error:
        problems.append(format_validation_error(error))
    problems.extend(duplicate_ids(data))
    if problems or profile is None:
        raise UserError("Invalid profile:\n" + "\n".join(problems))
    return profile


def load_profile(path: Path) -> Profile:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise UserError(f"Profile not found at {path}. Copy profile.example.json there and fill it in.") from error
    try:
        data = parse_json(text)
    except json.JSONDecodeError as error:
        raise UserError(f"Profile at {path} is not valid JSON ({error}). {EXAMPLE_HINT}") from error
    try:
        return parse_profile(data)
    except UserError as error:
        raise UserError(f"{error}\nFile: {path}. {EXAMPLE_HINT}") from error


ReadProfile = Callable[[], Profile]
"""Raises UserError when the profile is missing or invalid: that is the user's to fix."""


def create_profile_reader(path: Path) -> ReadProfile:
    """Reads the file on every call, so profile edits apply without a server restart."""
    return lambda: load_profile(path)
