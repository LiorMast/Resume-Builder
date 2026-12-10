"""The auto-apply API: the job's form link, the field bank, sending, review and tracking (needs Postgres)."""
import pytest

from tests.test_api import _job, client  # noqa: F401  (the app with a profile, parts and keywords)

pytestmark = pytest.mark.usefixtures("db")


def test_job_apply_url_set_and_validated(client):  # noqa: F811
    view = _job(client, apply_url="https://job-boards.greenhouse.io/acme/jobs/1")
    job_id = view["job"]["id"]
    assert view["job"]["apply_url"] == "https://job-boards.greenhouse.io/acme/jobs/1"
    r = client.patch(f"/api/jobs/{job_id}", json={"apply_url": "ftp://x"})
    assert r.status_code == 400 and "http" in r.json["error"]
    r = client.patch(f"/api/jobs/{job_id}", json={"apply_url": " https://jobs.lever.co/a/1/apply "})
    assert r.status_code == 200 and r.json["job"]["apply_url"] == "https://jobs.lever.co/a/1/apply"
    assert client.patch(f"/api/jobs/{job_id}", json={"apply_url": ""}).json["job"]["apply_url"] == ""
    assert client.post("/api/jobs", json={"title": "X", "apply_url": "javascript:alert(1)"}).status_code == 400
