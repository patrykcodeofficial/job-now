from collections.abc import Callable

from jobnow.db.offer_store import OfferFilter, OfferStore
from jobnow.jobs.offer import Offer
from jobnow.jobs.search_tokens import to_search_tokens
from jobnow.jobs.types import DatabaseStatus, JobSummary, SearchJobsParams, SearchJobsResult
from jobnow.sync.meta import META_LAST_COMPLETED_AT, META_LAST_SITEMAP_AT, META_SITEMAP_OFFERS

SearchJobs = Callable[[SearchJobsParams], SearchJobsResult]


def to_summary(offer: Offer) -> JobSummary:
    return JobSummary(
        id=offer.id,
        title=offer.title,
        company=offer.company,
        seniority=offer.seniority,
        salaries=offer.salaries,
        keywords=offer.keywords,
        work_modes=offer.work_modes,
        contract_types=offer.contract_types,
        cities=offer.cities,
        posted_at=offer.posted_at,
        url=offer.url,
        source=offer.source,
    )


def database_status(store: OfferStore) -> DatabaseStatus:
    sitemap_offers = store.get_meta(META_SITEMAP_OFFERS)
    return DatabaseStatus(
        offers=store.count(),
        sitemap_offers=None if sitemap_offers is None else int(sitemap_offers),
        last_sitemap_at=store.get_meta(META_LAST_SITEMAP_AT),
        last_sync_at=store.get_meta(META_LAST_COMPLETED_AT),
    )


def to_offer_filter(params: SearchJobsParams) -> OfferFilter:
    """Tool filters -> database filter (shared by search_jobs and match_jobs)."""
    return OfferFilter(
        terms=to_search_tokens(params.keyword or ""),
        seniority=params.seniority,
        remote=params.remote,
        city=params.city,
        contract_type=params.contract_type,
        min_monthly_salary=params.min_salary,
    )


def create_job_search(store: OfferStore) -> SearchJobs:
    """Searches the local copy of offers (filled by the sync loop)."""

    def search_jobs(params: SearchJobsParams) -> SearchJobsResult:
        offer_filter = to_offer_filter(params)
        if params.keyword is not None and not offer_filter.terms:
            return SearchJobsResult(
                jobs=[],
                shown=0,
                offset=params.offset,
                total=0,
                database=database_status(store),
            )
        page = store.search(offer_filter, params.limit, params.offset)
        return SearchJobsResult(
            jobs=[to_summary(offer) for offer in page.offers],
            shown=len(page.offers),
            offset=params.offset,
            total=page.total,
            database=database_status(store),
        )

    return search_jobs
