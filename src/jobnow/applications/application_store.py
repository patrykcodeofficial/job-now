import json
import os
import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Final

from pydantic import AfterValidator, Field, ValidationError

from jobnow.model import Model, PositiveSafeInt, format_validation_error
from jobnow.util.js_json import parse_json

FIX_HINT: Final = "Fix the file by hand; the server does not change it while it is invalid."
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _date(value: str) -> str:
    """A real calendar date as YYYY-MM-DD (zod: z.iso.date(), same message)."""
    try:
        if DATE_RE.fullmatch(value):
            date.fromisoformat(value)
            return value
    except ValueError:
        pass
    raise ValueError("Invalid ISO date")


class Application(Model):
    """One offer the user applied to. Title, company and URL are copied from the offer,
    because the sync deletes expired offers from the database."""

    offer_id: PositiveSafeInt
    title: str
    company: str
    url: str
    applied_on: Annotated[str, AfterValidator(_date)] = Field(
        description="Local date the offer was marked as applied, YYYY-MM-DD"
    )


class ApplicationsFile(Model):
    applications: list[Application]


@dataclass(frozen=True)
class AddResult:
    application: Application
    added: bool


@dataclass(frozen=True)
class ApplicationStore:
    list_all: Callable[[], list[Application]]
    """All entries, newest first."""
    add: Callable[[Application], AddResult]
    """Saves the entry unless its offer is already there; returns the stored entry either way."""


def read_applications(path: Path) -> list[Application]:
    """A missing file means no applications yet."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    try:
        data = parse_json(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"Applications file at {path} is not valid JSON ({error}). {FIX_HINT}") from error
    try:
        # strict: our own file must have the exact types ("7" is not an offer id)
        return ApplicationsFile.model_validate(data, strict=True).applications
    except ValidationError as error:
        raise ValueError(
            f"Invalid applications file at {path}:\n{format_validation_error(error)}\n{FIX_HINT}"
        ) from error


def write_applications(path: Path, applications: list[Application]) -> None:
    """Temp file + rename, so a reader (another server process too) never sees a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}-{uuid.uuid4()}.tmp")
    try:
        text = json.dumps(ApplicationsFile(applications=applications).model_dump(), ensure_ascii=False, indent=2)
        temp.write_bytes(f"{text}\n".encode())  # "\n" line ends on every OS, like the Node version
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def create_application_store(path: Path) -> ApplicationStore:
    """Offers the user applied to, in a JSON file of its own: the offer database is a rebuildable cache.

    Every call reads the file again and every write re-reads it first, because another server
    process (a second AI client) may have changed it meanwhile.
    """
    write_lock = threading.Lock()  # writes from this process run one at a time

    def list_applications() -> list[Application]:
        # Same day: the entry added later comes first (sorted() is stable, also with reverse=True).
        return sorted(reversed(read_applications(path)), key=lambda a: a.applied_on, reverse=True)

    def add(entry: Application) -> AddResult:
        with write_lock:
            applications = read_applications(path)
            existing = next((a for a in applications if a.offer_id == entry.offer_id), None)
            if existing is not None:
                return AddResult(application=existing, added=False)
            write_applications(path, [*applications, entry])
            return AddResult(application=entry, added=True)

    return ApplicationStore(list_all=list_applications, add=add)
