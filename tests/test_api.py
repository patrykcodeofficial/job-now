from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobnow.api import create_app
from jobnow.applications.application_store import create_application_store
from jobnow.applications.mark_applied import create_mark_applied
from jobnow.cv.match_jobs import create_match_jobs
from jobnow.cv.pdf import PageFit, PdfResult
from jobnow.cv.render_cv import create_render_cv
from jobnow.db.offer_store import create_offer_store
from jobnow.jobs.get_job import create_get_job
from jobnow.jobs.search import create_job_search
from jobnow.wiring import Services
from tests.helpers import example_profile, make_offer, tailored_cv_input


async def fake_pdf(_html: str) -> PdfResult:
    return PdfResult(pdf=b"%PDF-fake", fit=PageFit(fits_one_page=True, page_fill=0.8))


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    store = create_offer_store(":memory:")
    store.upsert(make_offer())
    store.upsert(make_offer(id=7, title="Senior Java Developer", seniority="senior", keywords=["Java"]))
    applications = create_application_store(tmp_path / "applications.json")
    get_job = create_get_job(store)

    def now() -> datetime:
        return datetime(2026, 12, 7, 12, 0)

    services = Services(
        search_jobs=create_job_search(store),
        get_job=get_job,
        match_jobs=create_match_jobs(store, applications),
        read_profile=example_profile,
        render_cv=create_render_cv(get_job, fake_pdf, tmp_path / "cv", now),
        mark_applied=create_mark_applied(store, applications, now),
        applications=applications,
    )
    with TestClient(create_app(services)) as test_client:
        yield test_client
    store.close()


def test_searches_jobs_with_camel_case_query_parameters(client: TestClient) -> None:
    response = client.get("/jobs", params={"keyword": "react", "contractType": "employment_contract", "limit": 5})
    assert response.status_code == 200
    body = response.json()
    assert (body["total"], body["shown"]) == (1, 1)
    assert body["jobs"][0]["workModes"] == ["hybrid"]
    assert body["database"]["offers"] == 2


def test_rejects_invalid_query_parameters(client: TestClient) -> None:
    assert client.get("/jobs", params={"limit": 99}).status_code == 422
    assert client.get("/jobs", params={"seniority": "guru"}).status_code == 422


def test_gets_one_job_or_404(client: TestClient) -> None:
    assert client.get("/jobs/495509").json()["description"] == "Build ads."
    missing = client.get("/jobs/12345")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Offer 12345 not found: it may have expired or not been synced yet."}


def test_matches_jobs_to_the_profile(client: TestClient) -> None:
    jobs = client.get("/match").json()["jobs"]
    assert [job["id"] for job in jobs] == [495509, 7]  # React + TypeScript are in the profile, Java is not
    assert jobs[0]["match"]["score"] == 1


def test_returns_the_profile(client: TestClient) -> None:
    assert client.get("/profile").json()["basics"]["name"] == "Jan Kowalski"


def test_renders_a_cv_and_rejects_one_that_breaks_the_rules(client: TestClient, tmp_path: Path) -> None:
    response = client.post("/cv", json={**tailored_cv_input(), "offerId": 495509})
    assert response.status_code == 200
    assert response.json()["fitsOnePage"] is True
    assert "hint" not in response.json()
    assert Path(response.json()["pdfPath"]).read_bytes() == b"%PDF-fake"

    invalid = client.post(
        "/cv", json={**tailored_cv_input(), "offerId": 495509, "skills": [{"name": "DevOps", "skills": ["Kubernetes"]}]}
    )
    assert invalid.status_code == 400
    assert '"Kubernetes" is not in the profile' in invalid.json()["detail"]


def test_marks_and_lists_applications(client: TestClient) -> None:
    assert client.get("/applications").json() == {"applications": [], "total": 0}

    marked = client.post("/applications", json={"offerId": 495509})
    assert marked.status_code == 200
    assert marked.json()["alreadyMarked"] is False
    assert client.post("/applications", json={"offerId": 495509}).json()["alreadyMarked"] is True
    assert client.post("/applications", json={"offerId": 404}).status_code == 404

    listed = client.get("/applications").json()
    assert listed["total"] == 1
    assert listed["applications"][0]["appliedOn"] == "2026-12-07"
    assert [job["id"] for job in client.get("/match").json()["jobs"]] == [7]


def test_documents_the_api(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) == {"/jobs", "/jobs/{offer_id}", "/match", "/profile", "/cv", "/applications"}
    parameters = [p["name"] for p in paths["/jobs"]["get"]["parameters"]]
    assert "contractType" in parameters
