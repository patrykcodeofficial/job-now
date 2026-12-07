from pydantic import Field, PositiveInt

from jobnow.applications.application_store import Application
from jobnow.model import Model


class MarkAppliedParams(Model):
    """Input of mark_applied."""

    offer_id: PositiveInt = Field(description="Offer id from search_jobs, match_jobs or get_job")


class MarkAppliedResult(Application):
    already_marked: bool = Field(
        description="true = the offer was marked before; the saved entry is returned unchanged"
    )


class ListApplicationsResult(Model):
    applications: list[Application] = Field(description="Newest first")
    total: int
