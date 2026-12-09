"""REST API over the same services as the MCP tools (FastAPI). Docs at /docs."""

import io
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Annotated

import uvicorn
from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

from jobnow.applications.application_store import create_application_store
from jobnow.applications.types import ListApplicationsResult, MarkAppliedParams, MarkAppliedResult
from jobnow.config import load_config
from jobnow.cv.profile import Profile
from jobnow.cv.tailored import TailoredCv
from jobnow.cv.types import MatchJobsParams, MatchJobsResult, RenderCvResult
from jobnow.db.offer_store import create_offer_store
from jobnow.errors import NotFoundError, UserError
from jobnow.http.fetch_text import create_fetch_text, create_http_client
from jobnow.jobs.types import JobDetails, SearchJobsParams, SearchJobsResult
from jobnow.model import PositiveSafeInt
from jobnow.wiring import Services, create_services, start_sync

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def create_app(services: Services, version: str = "0.0.0", lifespan: Lifespan | None = None) -> FastAPI:
    app = FastAPI(
        title="JobNow",
        description="IT jobs in Poland from a local copy of czyjesteldorado.pl, matched to a candidate profile, "
        "with one-page CVs tailored to an offer.",
        version=version,
        lifespan=lifespan,
        # Responses are documented with the same schemas as requests (camelCase, optional fields left out).
        separate_input_output_schemas=False,
    )

    # Plain `def` routes run in a worker thread, so SQLite and file reads do not block the event loop
    # (the offer store is safe to share between threads).

    @app.exception_handler(NotFoundError)
    async def not_found(_request: Request, error: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @app.exception_handler(UserError)
    async def user_error(_request: Request, error: UserError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(error)})

    @app.exception_handler(ValueError)
    async def value_error(_request: Request, error: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(error)})

    @app.exception_handler(RuntimeError)
    async def runtime_error(_request: Request, error: RuntimeError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(error)})

    @app.get("/jobs", summary="Search IT jobs in Poland")
    def search_jobs(params: Annotated[SearchJobsParams, Query()]) -> SearchJobsResult:
        return services.search_jobs(params)

    @app.get("/jobs/{offer_id}", summary="Get IT job offer details")
    def get_job(offer_id: PositiveSafeInt) -> JobDetails:
        job = services.get_job(offer_id)
        if job is None:
            raise NotFoundError(f"Offer {offer_id} not found: it may have expired or not been synced yet.")
        return job

    @app.get("/match", summary="Match IT jobs to the candidate profile")
    def match_jobs(params: Annotated[MatchJobsParams, Query()]) -> MatchJobsResult:
        return services.match_jobs(services.read_profile(), params)

    @app.get("/profile", summary="Get candidate profile")
    def get_profile() -> Profile:
        return services.read_profile()

    @app.post("/cv", summary="Render a tailored CV to PDF")
    async def render_cv(cv: TailoredCv) -> RenderCvResult:
        return await services.render_cv(services.read_profile(), cv)

    @app.get("/applications", summary="List job applications")
    def list_applications() -> ListApplicationsResult:
        entries = services.applications.list_all()
        return ListApplicationsResult(applications=entries, total=len(entries))

    @app.post("/applications", summary="Mark a job offer as applied")
    def mark_applied(params: MarkAppliedParams) -> MarkAppliedResult:
        return services.mark_applied(params.offer_id)

    return app


def main() -> None:
    if isinstance(sys.stderr, io.TextIOWrapper):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    config = load_config()
    store = create_offer_store(config.db_path)
    services = create_services(config, store, create_application_store(config.applications_path))

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        http_client = create_http_client(config.user_agent, config.request_timeout_ms)
        sync_loop = (
            start_sync(config, store, create_fetch_text(http_client, config.request_timeout_ms))
            if config.sync.enabled
            else None
        )
        try:
            yield
        finally:
            if sync_loop is not None:
                await sync_loop.stop()
            await http_client.aclose()
            store.close()

    uvicorn.run(create_app(services, config.version, lifespan), host=config.api_host, port=config.api_port)


if __name__ == "__main__":
    main()
