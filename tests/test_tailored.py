from jobnow.cv.tailored import apply_tailored, validate_tailored
from tests.helpers import example_profile, tailored_cv

PROFILE = example_profile()


def test_accepts_a_cv_built_from_the_profile() -> None:
    assert validate_tailored(PROFILE, tailored_cv()) == []


def test_rejects_an_invented_skill_and_lists_the_allowed_ones() -> None:
    problems = validate_tailored(PROFILE, tailored_cv(skills=["React", "Kubernetes", "react"]))
    assert problems == [
        'skills: "Kubernetes" is not in the profile',
        'skills: "react" is listed twice',
        f"skills allowed (from the profile): {', '.join(PROFILE.skills)}",
    ]


def test_rejects_unknown_ids_duplicates_and_missing_jobs() -> None:
    problems = validate_tailored(
        PROFILE,
        tailored_cv(
            experience=[{"id": "acme", "highlights": ["A"]}, {"id": "google", "highlights": ["B"]}],
            projects=[
                {"id": "jobnow", "highlights": ["C"]},
                {"id": "jobnow", "highlights": ["D"]},
                {"id": "acme", "highlights": ["E"]},
            ],
        ),
    )
    assert problems == [
        'experience: unknown id "google" (profile ids: acme, example-labs)',
        'experience: "example-labs" is missing; include every job from the profile',
        'projects: "jobnow" is listed twice',
        'projects: unknown id "acme" (profile ids: jobnow)',
    ]


def test_rejects_more_highlights_than_the_profile_item_has_or_none() -> None:
    problems = validate_tailored(
        PROFILE,
        tailored_cv(
            experience=[
                {"id": "acme", "highlights": ["1", "2", "3", "4"]},
                {"id": "example-labs", "highlights": []},
            ]
        ),
    )
    assert problems == [
        'experience "acme": 4 highlights, allowed 1–3 (the profile item has 3)',
        'experience "example-labs": 0 highlights, allowed 1–2 (the profile item has 2)',
    ]


def test_allows_a_project_without_highlights_when_the_profile_has_none() -> None:
    bare = PROFILE.model_copy(update={"projects": [p.model_copy(update={"highlights": []}) for p in PROFILE.projects]})
    assert validate_tailored(bare, tailored_cv(projects=[{"id": "jobnow", "highlights": []}])) == []
    assert validate_tailored(bare, tailored_cv(projects=[{"id": "jobnow", "highlights": ["X"]}])) == [
        'projects "jobnow": 1 highlights, allowed 0 (the profile item has 0)'
    ]


def test_accepts_translations_that_match_the_profile() -> None:
    cv = tailored_cv(
        education=[{"degree": "BSc", "field": "Computer Science"}],
        languages=[{"name": "Polish", "level": "native"}, {"name": "English", "level": "B2"}],
    )
    assert validate_tailored(PROFILE, cv) == []


def test_rejects_translations_of_things_the_profile_does_not_have() -> None:
    no_location = PROFILE.model_copy(
        update={
            "experience": [job.model_copy(update={"location": None}) for job in PROFILE.experience],
            "education": [entry.model_copy(update={"field": None}) for entry in PROFILE.education],
        }
    )
    cv = tailored_cv(
        experience=[
            {"id": "acme", "highlights": ["A"], "location": "Wrocław (hybrid)"},
            {"id": "example-labs", "highlights": ["B"]},
        ],
        education=[{"degree": "BSc", "field": "Computer Science"}],
        languages=[{"name": "English", "level": "B2"}],
    )
    assert validate_tailored(no_location, cv) == [
        'experience "acme": location given, but the profile job has none',
        "education 1: field given, but the profile entry has none",
        "languages: 1 entries, the profile has 2",
    ]
    assert validate_tailored(PROFILE, tailored_cv(education=[])) == ["education: 0 entries, the profile has 1"]


def test_uses_the_profile_spelling_and_job_order_and_the_cv_projects_and_highlights() -> None:
    content = apply_tailored(PROFILE, tailored_cv())
    assert content.skills == ["React", "TypeScript", "Node.js"]
    assert [(e.id, e.company, len(e.highlights)) for e in content.experience] == [
        ("acme", "Acme Software", 2),
        ("example-labs", "Example Labs", 1),
    ]
    assert [(p.id, p.highlights) for p in content.projects] == [("jobnow", ["Synchronizacja w tle i migracje SQLite."])]
    assert content.education == PROFILE.education
    assert content.languages == PROFILE.languages


def test_prints_translated_location_description_education_and_languages() -> None:
    content = apply_tailored(
        PROFILE,
        tailored_cv(
            language="en",
            experience=[
                {"id": "acme", "highlights": ["Customer portal in React."], "location": "Wrocław (hybrid)"},
                {"id": "example-labs", "highlights": ["React components."]},
            ],
            projects=[
                {
                    "id": "jobnow",
                    "highlights": ["Background sync."],
                    "description": "MCP server for IT job offers in Poland.",
                }
            ],
            education=[{"degree": "BSc in Engineering", "field": "Computer Science"}],
            languages=[{"name": "Polish", "level": "native"}, {"name": "English", "level": "B2"}],
        ),
    )
    assert [e.location for e in content.experience] == ["Wrocław (hybrid)", "zdalnie"]
    assert content.projects[0].description == "MCP server for IT job offers in Poland."
    education = content.education[0]
    assert (education.institution, education.degree, education.field) == (
        "Politechnika Wrocławska",
        "BSc in Engineering",
        "Computer Science",
    )
    assert [(lang.name, lang.level) for lang in content.languages] == [("Polish", "native"), ("English", "B2")]
