from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import Field

from jobnow.cv.match import skill_key
from jobnow.cv.profile import Basics, Education, Experience, Language, Profile, Project
from jobnow.model import Model, Omittable, PositiveSafeInt, Trimmed

CvLanguage = Literal["pl", "en"]

TRANSLATION_NOTE = "Only when the CV language differs from the profile's; same meaning, translated."


class Item(Model):
    id: Trimmed = Field(description="id of the item in the profile")
    highlights: list[Trimmed] = Field(
        description="The item's profile highlights, picked and rephrased for the offer: at least 1, "
        "at most as many as the profile has. Same facts only."
    )


class ExperienceItem(Item):
    location: Omittable[Trimmed] = Field(
        default=None, description=f"The profile location of this job in the CV language. {TRANSLATION_NOTE}"
    )


class ProjectItem(Item):
    description: Omittable[Trimmed] = Field(
        default=None, description=f"The profile description of this project in the CV language. {TRANSLATION_NOTE}"
    )


class EducationText(Model):
    degree: Trimmed
    field: Omittable[Trimmed] = None


class LanguageText(Model):
    name: Trimmed
    level: Trimmed


class TailoredCv(Model):
    """A CV for one offer, written by the AI client. It only selects, orders, rephrases and translates the
    profile; names, companies, dates and the list of schools and languages always come from the profile."""

    offer_id: PositiveSafeInt = Field(description="Offer id from match_jobs / search_jobs")
    language: CvLanguage = Field(description="The offer's language; every text below must be written in it")
    headline: Trimmed = Field(
        description="Job title under the name, aimed at the offer and true to the profile, "
        "e.g. 'Frontend Developer (React, TypeScript)'"
    )
    summary: Trimmed = Field(description="2–3 sentences for this offer, using only facts from the profile")
    skills: list[Trimmed] = Field(
        min_length=1, description="Skills from the profile only, the ones the offer asks for first"
    )
    experience: list[ExperienceItem] = Field(
        description="Every job from the profile, by id. Printed in the profile's (chronological) order."
    )
    projects: list[ProjectItem] = Field(
        default_factory=list,
        description="The profile projects most relevant to the offer, by id, in the order to print them. May be empty.",
    )
    education: Omittable[list[EducationText]] = Field(
        default=None,
        description=f"Degree and field of each profile education entry, same order and count. {TRANSLATION_NOTE}",
    )
    languages: Omittable[list[LanguageText]] = Field(
        default=None, description=f"Name and level of each profile language, same order and count. {TRANSLATION_NOTE}"
    )


@dataclass(frozen=True)
class CvContent:
    """Everything the template prints, with the CV's choices applied to the profile."""

    language: CvLanguage
    basics: Basics
    headline: str
    summary: str
    skills: list[str]
    experience: list[Experience]
    projects: list[Project]
    education: list[Education]
    languages: list[Language]


class HasHighlights(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def highlights(self) -> list[str]: ...


def check_items(
    section: Literal["experience", "projects"],
    source: Sequence[HasHighlights],
    chosen: Sequence[HasHighlights],
    problems: list[str],
) -> None:
    by_id = {item.id: item for item in source}
    seen: set[str] = set()
    for item in chosen:
        original = by_id.get(item.id)
        if original is None:
            problems.append(f'{section}: unknown id "{item.id}" (profile ids: {", ".join(by_id) or "none"})')
            continue
        if item.id in seen:
            problems.append(f'{section}: "{item.id}" is listed twice')
            continue
        seen.add(item.id)
        # Highlights allowed: 1..n, or none when the profile item has none.
        maximum = len(original.highlights)
        minimum = min(1, maximum)
        if not minimum <= len(item.highlights) <= maximum:
            allowed = str(maximum) if minimum == maximum else f"{minimum}–{maximum}"
            problems.append(
                f'{section} "{item.id}": {len(item.highlights)} highlights, allowed {allowed} '
                f"(the profile item has {maximum})"
            )
    if section == "experience":
        for item_id in by_id:
            if item_id not in seen:
                problems.append(f'experience: "{item_id}" is missing; include every job from the profile')


def check_translations(profile: Profile, cv: TailoredCv, problems: list[str]) -> None:
    """Translations may only restate what the profile has: no location, field, school or language it lacks."""
    jobs = {job.id: job for job in profile.experience}
    for item in cv.experience:
        job = jobs.get(item.id)
        if item.location is not None and job is not None and job.location is None:
            problems.append(f'experience "{item.id}": location given, but the profile job has none')
    if cv.education is not None:
        if len(cv.education) != len(profile.education):
            problems.append(f"education: {len(cv.education)} entries, the profile has {len(profile.education)}")
        else:
            for index, (text, entry) in enumerate(zip(cv.education, profile.education, strict=True), start=1):
                if text.field is not None and entry.field is None:
                    problems.append(f"education {index}: field given, but the profile entry has none")
    if cv.languages is not None and len(cv.languages) != len(profile.languages):
        problems.append(f"languages: {len(cv.languages)} entries, the profile has {len(profile.languages)}")


def validate_tailored(profile: Profile, cv: TailoredCv) -> list[str]:
    """Every way the CV breaks the profile rules; empty = valid."""
    problems: list[str] = []
    known = {skill_key(s) for s in profile.skills}
    used: set[str] = set()
    unknown_skill = False
    for skill in cv.skills:
        key = skill_key(skill)
        if key not in known:
            problems.append(f'skills: "{skill}" is not in the profile')
            unknown_skill = True
        elif key in used:
            problems.append(f'skills: "{skill}" is listed twice')
        used.add(key)
    if unknown_skill:
        problems.append(f"skills allowed (from the profile): {', '.join(profile.skills)}")
    check_items("experience", profile.experience, cv.experience, problems)
    check_items("projects", profile.projects, cv.projects, problems)
    check_translations(profile, cv, problems)
    return problems


def apply_tailored(profile: Profile, cv: TailoredCv) -> CvContent:
    """Applies a validated CV to the profile: profile spelling of skills, experience in profile order,
    translated texts where the CV gives them."""
    spelling = {skill_key(s): s for s in profile.skills}
    chosen_jobs = {item.id: item for item in cv.experience}
    projects = {p.id: p for p in profile.projects}

    experience: list[Experience] = []
    for job in profile.experience:
        chosen = chosen_jobs.get(job.id)
        if chosen is not None:
            update: dict[str, object] = {"highlights": chosen.highlights}
            if chosen.location:
                update["location"] = chosen.location
            experience.append(job.model_copy(update=update))

    chosen_projects: list[Project] = []
    for item in cv.projects:
        project = projects.get(item.id)
        if project is not None:
            update = {"highlights": item.highlights}
            if item.description:
                update["description"] = item.description
            chosen_projects.append(project.model_copy(update=update))

    education: list[Education] = []
    for index, entry in enumerate(profile.education):
        text = cv.education[index] if cv.education is not None and index < len(cv.education) else None
        if text is None:
            education.append(entry)
        else:
            update = {"degree": text.degree}
            if text.field:
                update["field"] = text.field
            education.append(entry.model_copy(update=update))

    languages = [
        Language(name=cv.languages[index].name, level=cv.languages[index].level)
        if cv.languages is not None and index < len(cv.languages)
        else language
        for index, language in enumerate(profile.languages)
    ]

    return CvContent(
        language=cv.language,
        basics=profile.basics,
        headline=cv.headline,
        summary=cv.summary,
        skills=[spelling.get(skill_key(s), s) for s in cv.skills],
        experience=experience,
        projects=chosen_projects,
        education=education,
        languages=languages,
    )
