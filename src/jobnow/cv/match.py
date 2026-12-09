import re
from collections.abc import Sequence
from typing import Final

from jobnow.cv.types import SkillMatch
from jobnow.jobs.search_tokens import normalize_text
from jobnow.util.numbers import round_half_up

JS_SUFFIX_RE = re.compile(r"^(.{2,}?)(?:\.|\s+)?js\Z")
"""React.js, ReactJS, React JS -> react; Node.js, NodeJS, Node JS -> node. A bare "JS" is left alone."""

SKILL_ALIASES: Final = {"js": "javascript", "ts": "typescript", "postgres": "postgresql"}
"""Short names that offers use for the same technology (seen in the offer data)."""


def skill_key(name: str) -> str:
    """Skill names compare ignoring case, Polish letters, surrounding spaces, a ".js"/"js" suffix
    and a few short aliases, so "React.js" = "React" and "Postgres" = "PostgreSQL".
    Different technologies stay different: "React Native" != "React", "Java" != "JavaScript".
    """
    key = JS_SUFFIX_RE.sub(r"\1", normalize_text(name.strip()))
    return SKILL_ALIASES.get(key, key)


def match_skills(profile_skills: Sequence[str], offer_keywords: Sequence[str]) -> SkillMatch:
    """Scores an offer's technologies against the profile's skills (names compared by skill_key)."""
    own = {skill_key(s) for s in profile_skills}
    seen: set[str] = set()
    matched: list[str] = []
    missing: list[str] = []
    for keyword in offer_keywords:
        key = skill_key(keyword)
        if key == "" or key in seen:
            continue
        seen.add(key)
        (matched if key in own else missing).append(keyword)
    total = len(matched) + len(missing)
    score = 0 if total == 0 else round_half_up(len(matched) / total, 2)
    return SkillMatch(score=score, matched=matched, missing=missing)
