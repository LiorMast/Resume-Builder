"""Building and saving a job's resume without a request, as the send queue's worker does."""
import pytest

from backend import resumes, store
from tests.fake_llm import FakeClient
from tests.test_api import UNCLEAR, _bullets, _job, client  # noqa: F401  (client is a fixture)
from tools.generate import resume_slots

pytestmark = pytest.mark.usefixtures("db")


def test_build_saves_the_resume_the_job_page_shows(client):
    view = _job(client)
    jid = view["job"]["id"]
    store.set_coverage(jid, {"matched": 0, "wanted": 99})  # creating the job noted the real one already
    version = resumes.build(store.get_job(jid), None)
    assert version["resume"]["title"] == view["resume"]["title"] == "Backend Engineer"
    assert [b["text"] for b in _bullets(version)] == [b["text"] for b in _bullets(view)] != []
    assert store.list_jobs()[0]["coverage"] == resumes.coverage(version["resume"])


def test_build_names_an_unclear_title(client):
    job = store.get_job(_job(client, title=UNCLEAR)["job"]["id"])
    assert resumes.build(job, FakeClient([{"title": "Backend Developer"}]))["title"] == "Backend Developer"
    assert store.get_job(job["id"])["headline"] == "Backend Developer"


@pytest.mark.parametrize("ai", [None, FakeClient([])])  # not set up; no reply
def test_build_goes_on_with_the_default_title(client, ai):
    job = store.get_job(_job(client, title=UNCLEAR)["job"]["id"])
    assert resumes.build(job, ai)["title"] == "Support Engineer"
    assert store.get_job(job["id"])["headline"] == ""  # the job page asks again


def test_build_uses_every_linked_short_version(client):
    view = _job(client)
    jid = view["job"]["id"]
    first, second = [s["slot"] for s in resume_slots(view["resume"]) if s["kind"] == "bullet"][:2]
    items = [{"slot": first, "text": "Short one."}, {"slot": second, "text": "Short two."}]
    linked = client.post(f"/api/jobs/{jid}/shorts", json={"items": items})
    assert linked.status_code == 200, linked.json
    assert {"Short one.", "Short two."} <= {b["text"] for b in _bullets(resumes.build(store.get_job(jid), None))}
