"""The job feed through the API and the database (skipped when Postgres is not running). Board answers are the
offline fixtures from test_feed."""
import time
from datetime import timedelta

import pytest

from backend.feed import boards, data, pool as P
from tests.test_api import client  # noqa: F401 (fixture: profile, parts and keyword dictionary loaded)
from tests.test_feed import COMPANIES, fake_fetch

pytestmark = pytest.mark.usefixtures("db")
ALL = {"window": "all"}


@pytest.fixture
def feed(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(boards, "http_get", fake_fetch)
    r = client.put("/api/feed/companies", json={"companies": COMPANIES})
    assert r.status_code == 200 and len(r.json["companies"]) == 4
    return client


def _fetch(client):
    """Fetch now, as the page does: start the fetch, then ask until it is done; the run's summary."""
    r = client.post("/api/feed/fetch", json={})
    assert r.status_code == 202 and r.json["running"], r.json
    for _ in range(500):
        status = client.get("/api/feed/fetch").json
        if not status["running"]:
            assert not status["error"] and status["done"] == status["total"], status
            return status["result"]
        time.sleep(0.01)
    raise AssertionError("the fetch did not finish")


def _search(client, **kw):
    r = client.post("/api/feed/search", json={"facets": ALL, **kw})
    assert r.status_code == 200, r.json
    return r.json


def _titles(answer):
    return [x["job"]["title"] for x in answer["results"]]


def test_default_companies_until_a_list_is_saved(client):  # noqa: F811
    defaults = client.get("/api/feed/companies").json["companies"]
    assert len(defaults) > 50 and all(c["enabled"] for c in defaults)
    assert client.put("/api/feed/companies", json={"companies": []}).json["companies"] == []
    assert client.post("/api/feed/fetch", json={}).status_code == 400  # an empty list stays empty
    empty = _search(client)
    assert empty["results"] == [] and empty["pool_size"] == 0 and empty["fetched_at"] == ""


def test_fetch_twice_then_search(feed):
    first = _fetch(feed)
    assert (first["fetched"], first["added"], first["total"], first["errors"]) == (4, 4, 4, {})
    again = _fetch(feed)
    assert (again["added"], again["updated"], again["total"]) == (0, 4, 4)

    answer = _search(feed, show="all")
    assert answer["total"] == 4 and answer["pool_size"] == 4 and answer["n_companies"] == 4
    assert answer["fetched_at"] and answer["can_score"] and not answer["has_roles"]
    top = answer["results"][0]
    assert set(top) == {"job", "score", "status"} and top["job"]["is_new"]
    assert answer["counts"]["source"] == {"greenhouse": 1, "lever": 1, "ashby": 1, "comeet": 1}
    assert answer["years"] == {"stated": 3, "unknown": 1}
    he = _search(feed, show="all", facets={**ALL, "language": ["he"]})
    assert _titles(he) == ["מפתח/ת Full Stack"] and he["base_total"] == 4 and he["active"] == ["window", "language"]


def test_profile_hides_and_paging(feed):
    _fetch(feed)
    saved = feed.put("/api/feed/profile", json={"roles": [{"name": "Backend", "titles": ["Backend Engineer"]}],
                                                "junk": 1}).json
    assert saved["roles"] == [{"name": "Backend", "titles": ["Backend Engineer"], "active": True}]
    assert feed.get("/api/feed/profile").json == saved
    answer = _search(feed)
    assert _titles(answer) == ["Junior Backend Engineer"] and answer["hidden"] == 3 and answer["has_roles"]
    assert _search(feed, page=9)["page"] == 0  # past the end: the last page
    assert feed.post("/api/feed/search", json={"show": "nope"}).status_code == 400


def test_save_remove_restore(feed):
    _fetch(feed)
    gid = "greenhouse:acme:101"
    assert feed.post("/api/feed/status", json={"id": gid, "status": "removed"}).json["status"] == "removed"
    assert "Junior Backend Engineer" not in _titles(_search(feed))
    assert _titles(_search(feed, show="removed")) == ["Junior Backend Engineer"]
    feed.post("/api/feed/status", json={"id": gid, "status": None})
    assert "Junior Backend Engineer" in _titles(_search(feed))
    feed.post("/api/feed/status", json={"id": gid, "status": "saved"})
    assert [x["status"] for x in _search(feed, show="saved")["results"]] == ["saved"]
    assert feed.post("/api/feed/status", json={"id": "nope", "status": "saved"}).status_code == 404
    assert feed.post("/api/feed/status", json={"id": gid, "status": "applied"}).status_code == 400


def test_closed_postings_pruned_unless_saved(feed, monkeypatch):
    _fetch(feed)
    feed.post("/api/feed/status", json={"id": "lever:beta:abc", "status": "saved"})
    feed.post("/api/feed/manual", json={"title": "Found it myself"})
    jobs, _, _ = data.load_pool()
    long_ago = P.iso(P.now_utc() - timedelta(days=P.PRUNE_DAYS + 1))
    for j in jobs.values():
        j.last_seen = long_ago
    data.save_pool(jobs)
    monkeypatch.setattr(boards, "http_get", lambda url: [] if "lever" in url or "comeet" in url else {"jobs": []})
    assert _fetch(feed)["pruned"] == 3     # Greenhouse, Ashby and Comeet closed
    jobs, status, _ = data.load_pool()
    assert {j.source for j in jobs.values()} == {"lever", "manual"} and status == {"lever:beta:abc": "saved"}


def test_manual_add_dedupes_against_the_pool(feed):
    _fetch(feed)
    assert feed.post("/api/feed/manual", json={"title": " "}).status_code == 400
    r = feed.post("/api/feed/manual", json={"title": "Junior Backend Engineer", "company": "Acme Ltd.",
                                            "location": "Tel Aviv", "url": "https://example.com/j/1"})
    assert r.status_code == 201 and not r.json["added"]           # the same posting as the Greenhouse one
    jobs, _, _ = data.load_pool()
    assert jobs["greenhouse:acme:101"].also_at[0]["source"] == "manual"
    r = feed.post("/api/feed/manual", json={"title": "Night Guard", "description": "Shifts in Haifa"})
    assert r.json["added"] and _titles(_search(feed, show="all", facets={**ALL, "source": ["manual"]})) == \
        ["Night Guard"]


def test_assistant_presets_companies_and_titles(feed):
    parsed = feed.post("/api/feed/parse-query", json={"text": "junior, remote, astronaut",
                                                       "facets": {"city": ["Haifa"]}}).json
    assert parsed["applied"] == {"level": ["junior"], "work_model": ["remote"]}
    assert parsed["facets"]["city"] == ["Haifa"] and parsed["leftover"] == ["astronaut"]
    fresh = feed.post("/api/feed/parse-query", json={"text": "junior", "facets": {"city": ["Haifa"]},
                                                     "fresh": True}).json
    assert fresh["facets"]["city"] == []

    feed.put("/api/feed/presets", json={"name": " Junior TLV ", "facets": {"level": ["junior"], "bogus": 1}})
    feed.put("/api/feed/presets", json={"name": "Remote", "facets": {"work_model": ["remote"]}})
    presets = feed.get("/api/feed/presets").json
    assert list(presets) == ["Junior TLV", "Remote"] and presets["Junior TLV"]["level"] == ["junior"]
    assert "bogus" not in presets["Junior TLV"]
    assert list(feed.delete("/api/feed/presets?name=Remote").json) == ["Junior TLV"]
    assert feed.put("/api/feed/presets", json={"name": ""}).status_code == 400

    got = feed.put("/api/feed/companies", json={"companies": [{"ats": "bogus", "board": "x"},
                                                              {"ats": "lever", "board": " beta ", "enabled": False}]})
    assert got.json["companies"] == [{"ats": "lever", "board": "beta", "company": "", "enabled": False, "url": ""}]
    assert [s["ats"] for s in got.json["systems"]] == ["greenhouse", "lever", "ashby", "comeet", "smartrecruiters",
                                                      "jobvite", "successfactors", "radancy", "workday", "careers_page",
                                                      "linkedin"]
    assert feed.post("/api/feed/fetch", json={}).status_code == 400   # the only company is switched off
    assert "SDET" in feed.get("/api/feed/suggest-titles?role=QA Automation").json


def test_tailor_creates_a_tracker_job_once(feed):
    _fetch(feed)
    job = next(x["job"] for x in _search(feed, show="all")["results"] if x["job"]["source"] == "greenhouse")
    posting = {"title": job["title"], "company": job["company"], "location": job["location"], "url": job["url"],
               "posting": job["description"]}
    first = feed.post("/api/jobs", json=posting)
    assert first.status_code == 201 and "Python" in first.json["resume"]["matched"]
    again = feed.post("/api/jobs", json=posting)
    assert again.status_code == 409 and again.json["job_id"] == first.json["job"]["id"]


def test_postings_are_tagged_once_per_text_and_dictionary(feed, monkeypatch):
    from backend import store
    from tests.test_api import KEYWORDS
    _fetch(feed)
    _, _, tags = data.load_pool()
    assert tags["greenhouse:acme:101"] == ["Backend Development", "Docker", "Python", "SQL"]
    calls = []
    monkeypatch.setattr(data, "tag_keywords", lambda text, kws: calls.append(text) or [])
    _fetch(feed)
    assert calls == []                                                 # same texts, same dictionary
    store.put_doc("keywords", {**KEYWORDS, "Zig": {"category": "Languages", "aliases": ["Zig"]}})
    _fetch(feed)
    assert len(calls) == 4


def test_export_import_keeps_settings_saved_and_manual_postings(feed, tmp_path):
    from backend import store
    from backend.cli import export_feed, import_feed
    from tests.test_api import KEYWORDS
    _fetch(feed)
    feed.put("/api/feed/profile", json={"locations": ["Haifa"]})
    feed.put("/api/feed/presets", json={"name": "Remote", "facets": {"work_model": ["remote"]}})
    feed.post("/api/feed/status", json={"id": "lever:beta:abc", "status": "saved"})
    feed.post("/api/feed/status", json={"id": "ashby:gee:x1", "status": "removed"})
    feed.post("/api/feed/manual", json={"title": "Found it myself"})
    export_feed(tmp_path, echo=lambda *_: None)
    store.clear_all()
    store.put_doc("keywords", KEYWORDS)              # import-files loads the dictionary before the feed
    import_feed(tmp_path, echo=lambda *_: None)
    jobs, status, tags = data.load_pool()
    assert {j.source for j in jobs.values()} == {"lever", "manual"} and status == {"lever:beta:abc": "saved"}
    assert "Kubernetes" in tags["lever:beta:abc"]
    assert data.profile()["locations"] == ["Haifa"] and list(data.presets()) == ["Remote"]
    assert len(data.companies()) == 4


def test_a_pasted_links_board_is_offered_until_followed_or_skipped(feed):
    def suggest(url, company=""):
        r = feed.post("/api/feed/boards/suggest", json={"url": url, "company": company})
        assert r.status_code == 200, r.json
        return r.json["suggestion"]
    assert suggest("https://jobs.lever.co/beta/abc") is None                 # followed (fixture's lever:beta)
    assert suggest("https://www.linkedin.com/jobs/view/123", "Gee") is None   # followed by name, on Ashby
    offer = suggest("https://jobs.lever.co/delta/x1", "Delta")
    assert offer == {"ats": "lever", "board": "delta", "company": "Delta", "url": "https://jobs.lever.co/delta",
                     "check": [], "key": "lever:delta"}

    added = feed.post("/api/feed/companies", json={k: offer[k] for k in ("ats", "board", "company", "url")})
    assert added.status_code == 200 and added.json["companies"][-1]["board"] == "delta"
    again = feed.post("/api/feed/companies", json={"ats": "lever", "board": "DELTA", "company": "Delta"})
    assert len(again.json["companies"]) == 5                                  # kept once
    assert suggest("https://jobs.lever.co/delta/x2") is None

    offer = suggest("https://www.linkedin.com/jobs/view/456", "Epsilon")
    assert offer["check"] == ["board"]
    assert feed.post("/api/feed/boards/skip", json={"key": offer["key"]}).status_code == 200
    assert suggest("https://www.linkedin.com/jobs/view/789", "Epsilon") is None

    assert feed.post("/api/feed/companies", json={"ats": "comeet", "board": "08.004"}).status_code == 400
    assert feed.post("/api/feed/companies", json={"ats": "lever", "board": ""}).status_code == 400
    assert feed.post("/api/feed/companies", json={"ats": "bogus", "board": "x"}).status_code == 400
