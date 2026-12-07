from collections.abc import Callable

from jobnow.db.offer_store import OfferStore
from jobnow.jobs.search import to_summary
from jobnow.jobs.types import JobDetails

GetJob = Callable[[int], JobDetails | None]
"""Returns None when the offer is unknown or expired."""


def create_get_job(store: OfferStore) -> GetJob:
    def get_job(offer_id: int) -> JobDetails | None:
        offer = store.get(offer_id)
        if offer is None or offer.is_expired:
            return None
        return JobDetails(
            **dict(to_summary(offer)),
            workload_types=offer.workload_types,
            categories=offer.categories,
            description=offer.description,
        )

    return get_job
