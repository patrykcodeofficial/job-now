from collections.abc import Callable
from functools import cmp_to_key

from jobnow.applications.application_store import ApplicationStore
from jobnow.cv.match import match_skills
from jobnow.cv.profile import Profile
from jobnow.cv.types import MatchedJob, MatchJobsParams, MatchJobsResult, SkillMatch
from jobnow.db.offer_store import OfferCandidate, OfferStore
from jobnow.jobs.search import database_status, to_offer_filter, to_summary

MatchJobs = Callable[[Profile, MatchJobsParams], MatchJobsResult]

Ranked = tuple[OfferCandidate, SkillMatch]


def compare_newest(a: OfferCandidate, b: OfferCandidate) -> int:
    """Newest first; offers without a date last; then the higher id."""
    if a.posted_at != b.posted_at:
        if a.posted_at is None:
            return 1
        if b.posted_at is None:
            return -1
        return 1 if a.posted_at < b.posted_at else -1
    return b.id - a.id


def compare_ranked(a: Ranked, b: Ranked) -> int:
    """Best score first, then more matched technologies, then newest."""
    (offer_a, match_a), (offer_b, match_b) = a, b
    if match_a.score != match_b.score:
        return -1 if match_a.score > match_b.score else 1
    if len(match_a.matched) != len(match_b.matched):
        return len(match_b.matched) - len(match_a.matched)
    return compare_newest(offer_a, offer_b)


def create_match_jobs(store: OfferStore, applications: ApplicationStore) -> MatchJobs:
    """Ranks filtered offers by how well their technologies match the profile's skills.
    Skips offers the user applied to, unless asked."""

    def match_jobs(profile: Profile, params: MatchJobsParams) -> MatchJobsResult:
        offer_filter = to_offer_filter(params)
        if params.keyword is not None and not offer_filter.terms:
            return MatchJobsResult(
                jobs=[],
                shown=0,
                offset=params.offset,
                total=0,
                database=database_status(store),
            )
        applied = set() if params.include_applied else {a.offer_id for a in applications.list_all()}
        ranked: list[Ranked] = sorted(
            (
                (candidate, match_skills(profile.skills, candidate.keywords))
                for candidate in store.candidates(offer_filter)
                if candidate.id not in applied
            ),
            key=cmp_to_key(compare_ranked),
        )
        jobs: list[MatchedJob] = []
        for candidate, match in ranked[params.offset : params.offset + params.limit]:
            offer = store.get(candidate.id)
            if offer is not None and not offer.is_expired:  # None/expired = removed by sync meanwhile
                jobs.append(MatchedJob(**dict(to_summary(offer)), match=match))
        return MatchJobsResult(
            jobs=jobs, shown=len(jobs), offset=params.offset, total=len(ranked), database=database_status(store)
        )

    return match_jobs
