from collections.abc import Callable

from jobnow.applications.application_store import Application, ApplicationStore
from jobnow.applications.types import MarkAppliedResult
from jobnow.db.offer_store import OfferStore
from jobnow.errors import NotFoundError
from jobnow.util.time import Now, local_date

MarkApplied = Callable[[int], MarkAppliedResult]
"""Raises NotFoundError for an unknown offer."""


def create_mark_applied(store: OfferStore, applications: ApplicationStore, now: Now) -> MarkApplied:
    """Saves the offer's title, company and URL with today's date; an offer marked before is returned as is."""

    def mark_applied(offer_id: int) -> MarkAppliedResult:
        # Checked first: a marked offer may have been deleted from the database since.
        existing = next((a for a in applications.list_all() if a.offer_id == offer_id), None)
        if existing is not None:
            return MarkAppliedResult(**dict(existing), already_marked=True)

        offer = store.get(offer_id)
        if offer is None or offer.is_expired:
            raise NotFoundError(
                f"Offer {offer_id} not found in the local database: check the id (from search_jobs, match_jobs "
                "or get_job). Expired offers are deleted by the sync and cannot be marked."
            )
        saved = applications.add(
            Application(
                offer_id=offer.id,
                title=offer.title,
                company=offer.company,
                url=offer.url,
                applied_on=local_date(now()),
            )
        )
        return MarkAppliedResult(**dict(saved.application), already_marked=not saved.added)

    return mark_applied
