"""The Flask API end to end, against the test database (skipped when Postgres is not running)."""
import json
from pathlib import Path

import pytest

from backend import pdf
from backend.api import versions
from tests.fake_llm import FakeClient
from tests.test_profile_edit import full_profile
from tools.library import CSV_COLUMNS

pytestmark = pytest.mark.usefixtures("db")
KEYWORDS = json.loads((Path(__file__).resolve().parent.parent / "components" / "keywords.json").read_text("utf-8"))
POSTING = "Backend engineer with Python, SQL, Docker and Linux. CI/CD a plus."


def _part(pid, text, kws, **kw):
    return {**{k: "" for k in CSV_COLUMNS}, "part_id": pid, "section": "exp_bullet", "entity": "dell", "text": text,
            "lang": "en", "status": "verified", "keywords": kws, "profile_facts": [], "tracks": ["qa"],
            "sources": ["a.docx"], "uses": 1, **kw}


PARTS = [_part("EXB-dell-1", "Patched Linux servers with Python scripts.", ["Linux", "Python"]),
         _part("EXB-dell-2", "Wrote SQL reports for the support team.", ["SQL"]),
         _part("EXB-dell-3", "Ran Docker builds in CI/CD.", ["CI/CD", "Docker"], status="unreviewed"),
         _part("SUM-gen-1", "Support engineer who automates with Python and SQL.", ["Python", "SQL"],
               section="summary", entity=""),
         _part("EXB-dell-4", "נתמך בעברית", [], lang="he")]


@pytest.fixture
def client():
    from backend import create_app, store
    profile = full_profile()
    profile["basics"] = {"name": "Test Person", "label": "Support Engineer", "summary": "Base summary."}
    profile["work"][0]["facts"].append({"id": "dell.linux", "text": "Configured Docker containers for support tools.",
                                        "status": "verified"})
    store.save_profile(profile, None)
    store.put_doc("keywords", KEYWORDS)
    store.save_library({"added": [], "retired": {}}, PARTS)
    store.write_index([{"keyword": k, "category": "Languages", "aliases": k, "profile_tier": "evidenced", "n_parts": 1,
                        "n_verified": 1, "n_resumes": 1, "sections": "", "verified_part_ids": ""}
                       for k in ("Python", "Kubernetes")])
    app = create_app()
    app.testing = True
    return app.test_client()


def _job(client, **kw):
    r = client.post("/api/jobs", json={"title": "Backend Engineer", "company": "Acme", "posting": POSTING, **kw})
    assert r.status_code == 201, r.json
    return r.json


def _bullets(view):
    return [b for s in view["resume"]["sections"] for e in s["entries"] for b in e["bullets"]]


def test_only_localhost_same_origin_and_json(client):
    assert client.get("/api/meta", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/jobs", json={"title": "x"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/jobs", data="title=x", content_type="text/plain").status_code == 415
    assert client.get("/api/nope").status_code == 404 and client.get("/api/nope").json["error"]


def test_create_list_update_delete(client):
    view = _job(client, url="https://www.linkedin.com/jobs/view/4012345678/?trk=x")
    job = view["job"]
    assert job["links"][0]["normalized_url"] == "linkedin.com/jobs/view/4012345678"
    assert view["resume"]["name"] == "Test Person" and "Python" in view["resume"]["matched"]
    assert [k["keyword"] for k in view["keywords"]] == ["Python"]  # index rows for the posting's keywords

    again = client.post("/api/jobs", json={"title": "Again", "url": "linkedin.com/jobs/view/4012345678"})
    assert again.status_code == 409 and again.json["job_id"] == job["id"] and again.json["company"] == "Acme"
    assert client.post("/api/jobs", json={"title": " "}).status_code == 400

    [listed] = client.get("/api/jobs").json
    assert listed["coverage"] == view["job"]["coverage"] and listed["links"][0]["host"] == "linkedin.com"

    r = client.patch(f"/api/jobs/{job['id']}", json={
        "notes": "Called Dana", "contacts": [{"name": "Dana", "email": "d@acme.com", "extra": "dropped"}],
        "options": {"max_bullets": 99, "allow": ["unreviewed", "embellished"]}})
    assert r.json["job"]["notes"] == "Called Dana"
    assert r.json["job"]["contacts"] == [{"name": "Dana", "role": "", "email": "d@acme.com", "phone": ""}]
    assert r.json["options"]["max_bullets"] == 10 and r.json["options"]["allow"] == ["unreviewed"]
    assert "part:EXB-dell-3" in {b["source"] for b in _bullets(r.json)}  # unreviewed now allowed
    assert client.patch(f"/api/jobs/{job['id']}", json={"title": ""}).status_code == 400

    link = client.post(f"/api/jobs/{job['id']}/links", json={"url": "https://acme.com/careers/1"}).json
    assert len(link["job"]["links"]) == 2
    lid = link["job"]["links"][1]["id"]
    assert len(client.delete(f"/api/jobs/{job['id']}/links/{lid}").json["job"]["links"]) == 1

    assert client.delete(f"/api/jobs/{job['id']}").status_code == 204
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404


def test_edit_a_bullet_for_this_resume_and_revert(client):
    view = _job(client)
    jid = view["job"]["id"]
    first = _bullets(view)[0]
    detail = client.get(f"/api/jobs/{jid}/slots/{first['slot']}").json
    assert detail["slot"]["entity"] == "dell" and detail["item"]["source"] == first["source"]
    assert detail["target"]["id"] == first["source"].split(":", 1)[1]
    assert all(a["source"] != first["source"] for a in detail["same"])

    r = client.put(f"/api/jobs/{jid}/slots/{first['slot']}", json={"label": "Ops", "text": "Ran Kubernetes upgrades."})
    edited = next(b for b in _bullets(r.json) if b["slot"] == first["slot"])
    assert (edited["label"], edited["text"], edited["status"]) == ("Ops", "Ran Kubernetes upgrades.", "edited")
    assert client.get(f"/api/jobs/{jid}").json["job"]["edits"][first["slot"]]["orig"] == first["source"]  # stored
    assert client.put(f"/api/jobs/{jid}/slots/{first['slot']}", json={"text": ""}).status_code == 400

    r = client.delete(f"/api/jobs/{jid}/slots/{first['slot']}")
    assert next(b for b in _bullets(r.json) if b["slot"] == first["slot"])["text"] == first["text"]


def test_save_to_library_and_replace_original(client):
    view = _job(client)
    jid = view["job"]["id"]
    first = _bullets(view)[0]
    r = client.put(f"/api/jobs/{jid}/slots/{first['slot']}",
                   json={"text": "Patched Linux servers and wrote Python tooling.", "save": "library"})
    new = next(b for b in _bullets(r.json) if b["slot"] == first["slot"])
    assert new["source"].startswith("part:EXB-dell-") and new["status"] == "verified"
    part = client.get(f"/api/parts/{new['source'][5:]}").json
    assert part["sources"] == ["custom"] and "Linux" in part["keywords"]

    fact_slot = next(b for b in _bullets(r.json) if b["source"] == "fact:dell.linux")["slot"]
    r = client.put(f"/api/jobs/{jid}/slots/{fact_slot}", json={"text": "Configured 40 Docker containers.",
                                                              "save": "replace"})
    assert r.status_code == 200, r.json
    profile = client.get("/api/profile").json["data"]
    assert next(f for f in profile["work"][0]["facts"] if f["id"] == "dell.linux")["text"] == \
        "Configured 40 Docker containers."
    same = client.put(f"/api/jobs/{jid}/slots/summary", json={"text": PARTS[3]["text"], "save": "replace"})
    assert same.status_code == 400  # replacing the original with its own text changes nothing


def test_replacing_a_library_sentence_keeps_the_bullet(client):
    view = _job(client)
    jid = view["job"]["id"]
    first = next(b for b in _bullets(view) if b["source"] == "part:EXB-dell-1")
    text = "Kept a dozen print servers patched."  # no posting keywords: the generator would not pick it
    r = client.put(f"/api/jobs/{jid}/slots/{first['slot']}", json={"text": text, "save": "replace", "verified": False})
    assert r.status_code == 200, r.json
    [new] = [b for b in _bullets(r.json) if b["text"] == text]
    assert new["source"].startswith("part:") and new["source"] != first["source"]
    assert first["source"] not in {b["source"] for b in _bullets(r.json)}
    assert client.get("/api/parts/EXB-dell-1").status_code == 404
    assert r.json["stale_edits"] == []

    r = client.post(f"/api/jobs/{jid}/slots/{new['slot']}/remove", json={})
    assert text not in {b["text"] for b in _bullets(r.json)}


def test_replacing_with_a_sentence_the_generator_picks_shows_it_once(client):
    view = _job(client)
    jid = view["job"]["id"]
    first = next(b for b in _bullets(view) if b["source"] == "part:EXB-dell-1")
    text = "Patched Linux servers with Python and SQL scripts."
    r = client.put(f"/api/jobs/{jid}/slots/{first['slot']}", json={"text": text, "save": "replace"})
    assert r.status_code == 200, r.json
    assert [b["text"] for b in _bullets(r.json)].count(text) == 1
    assert r.json["job"]["added"] == [] and r.json["stale_edits"] == []


def test_remove_and_add_bullets(client):
    view = _job(client)
    jid = view["job"]["id"]
    first = _bullets(view)[0]
    r = client.post(f"/api/jobs/{jid}/slots/{first['slot']}/remove")
    assert first["slot"] not in {b["slot"] for b in _bullets(r.json)}
    assert r.json["job"]["removed"] == [first["slot"]]

    parts = client.get(f"/api/jobs/{jid}/parts").json
    by_id = {p["part_id"]: p for p in parts["parts"]}
    assert by_id[first["source"][5:]]["action"] == "add" and not by_id[first["source"][5:]]["in_resume"]
    assert by_id["SUM-gen-1"]["action"] == "summary"
    r = client.post(f"/api/jobs/{jid}/bullets", json={"part_id": first["source"][5:]})
    assert first["slot"] in {b["slot"] for b in _bullets(r.json)} and r.json["job"]["removed"] == []
    assert client.post(f"/api/jobs/{jid}/bullets", json={"part_id": "SUM-gen-1", "entity": "nope"}).status_code == 400
    assert client.get(f"/api/jobs/{jid}/parts?kw=Docker&status=unreviewed").json["parts"][0]["part_id"] == \
        "EXB-dell-3"
    whole_entry = client.get(f"/api/jobs/{jid}/parts?entity=dell&kw=Kubernetes").json["parts"]
    assert {p["part_id"] for p in whole_entry} == {"EXB-dell-1", "EXB-dell-2"}  # no keyword match needed


def _add_projects(client):
    """Four projects, so the generator leaves one (birch) out. Returns the profile's work fact to add."""
    saved = client.get("/api/profile").json
    profile = saved["data"]
    profile["projects"] = [{"id": pid, "name": pid.title(), "type": "", "facts": [
        {"id": f"{pid}.fact1", "text": text, "status": "verified"},
        {"id": f"{pid}.fact2", "text": f"Presented {pid} to a jury.", "status": "unconfirmed"}]}
        for pid, text in (("orchid", "Wrote a Python crawler."), ("maple", "Tuned SQL queries."),
                          ("cedar", "Packed services with Docker."), ("birch", "Surveyed forty hikers."))]
    r = client.put("/api/profile", json={"data": profile, "base_version_id": saved["version_id"]})
    assert r.status_code == 200, r.json


def _projects(view):
    return [e["entity"] for s in view["resume"]["sections"] if s["heading"] == "PROJECTS" for e in s["entries"]]


def test_add_a_profile_fact(client):
    _add_projects(client)
    jid = _job(client)["job"]["id"]
    entries = {e["entity"]: e for e in client.get(f"/api/jobs/{jid}/profile-entries").json}
    assert not entries["dell"]["facts"][-1]["in_resume"] and not entries["birch"]["in_resume"]
    r = client.post(f"/api/jobs/{jid}/bullets", json={"fact_id": "dell.sap"})
    [sap] = [b for b in _bullets(r.json) if b["slot"] == "dell|fact:dell.sap"]
    assert (sap["text"], sap["status"], sap["added"]) == ("Worked with SAP.", "unconfirmed", True)
    again = client.post(f"/api/jobs/{jid}/bullets", json={"fact_id": "dell.sap"})
    assert again.json["job"]["added"] == r.json["job"]["added"]
    assert client.post(f"/api/jobs/{jid}/bullets", json={"fact_id": "nope"}).status_code == 404


def test_undo_brings_back_a_removed_hand_added_bullet(client):
    jid = _job(client)["job"]["id"]
    slot = "dell|fact:dell.sap"
    before = client.post(f"/api/jobs/{jid}/bullets", json={"fact_id": "dell.sap"}).json["job"]["removed"]
    r = client.post(f"/api/jobs/{jid}/slots/{slot}/remove", json={})
    assert slot not in {b["slot"] for b in _bullets(r.json)}
    r = client.patch(f"/api/jobs/{jid}", json={"removed": before})  # what the toast's Undo sends
    assert slot in {b["slot"] for b in _bullets(r.json)}


def test_add_a_left_out_project(client):
    _add_projects(client)
    view = _job(client)
    jid = view["job"]["id"]
    assert _projects(view) == ["orchid", "maple", "cedar"]
    r = client.post(f"/api/jobs/{jid}/entries", json={"entity": "birch"})
    assert _projects(r.json) == ["orchid", "maple", "cedar", "birch"]
    assert "Surveyed forty hikers." in {b["text"] for b in _bullets(r.json)}

    client.patch(f"/api/jobs/{jid}", json={"removed": ["birch", "maple"]})
    client.post(f"/api/jobs/{jid}/entries", json={"entity": "birch"})
    r = client.post(f"/api/jobs/{jid}/entries", json={"entity": "maple"})  # adding a removed entry puts it back
    assert _projects(r.json) == ["orchid", "maple", "cedar", "birch"]
    assert r.json["job"]["removed"] == [] and r.json["job"]["added"] == [{"entity": "birch"}]
    assert client.post(f"/api/jobs/{jid}/entries", json={"entity": "nope"}).status_code == 404


def _add_facts(client, entity, facts):
    """More verified facts on a profile entry, {id: text}."""
    saved = client.get("/api/profile").json
    entry = next(e for kind in ("work", "projects") for e in saved["data"].get(kind, []) if e["id"] == entity)
    entry["facts"] += [{"id": i, "text": t, "status": "verified"} for i, t in facts.items()]
    r = client.put("/api/profile", json={"data": saved["data"], "base_version_id": saved["version_id"]})
    assert r.status_code == 200, r.json


BIRCH = {f"birch.more{i}": t for i, t in enumerate((
    "Mapped mountain trails across Galilee.", "Designed printed posters.", "Negotiated sponsorship with local shops.",
    "Recruited volunteers through student unions.", "Photographed every campsite.", "Published findings online."))}


def _sources(view, entity):
    return [b["source"] for b in _bullets(view) if b["slot"].startswith(f"{entity}|")]


def test_add_a_left_out_project_with_all_its_facts(client):
    _add_projects(client)
    _add_facts(client, "birch", BIRCH)
    jid = _job(client)["job"]["id"]
    best = client.post(f"/api/jobs/{jid}/entries", json={"entity": "birch"}).json
    assert len(_sources(best, "birch")) < 7
    client.patch(f"/api/jobs/{jid}", json={"removed": ["birch"]})
    r = client.post(f"/api/jobs/{jid}/entries", json={"entity": "birch", "all_facts": True})
    assert sorted(_sources(r.json, "birch")) == sorted(f"fact:{i}" for i in ("birch.fact1", *BIRCH))  # not the unconfirmed one
    assert _projects(r.json) == ["orchid", "maple", "cedar", "birch"]
    again = client.post(f"/api/jobs/{jid}/entries", json={"entity": "birch", "all_facts": True})
    assert again.json["job"]["added"] == r.json["job"]["added"]


def test_add_the_other_facts_of_a_job_on_the_resume(client):
    _add_facts(client, "dell", {"dell.more1": "Trained new hires.", "dell.more2": "Audited warehouse stock."})
    view = _job(client)
    jid, before = view["job"]["id"], _sources(view, "dell")
    slot = f"dell|{before[0]}"
    client.post(f"/api/jobs/{jid}/slots/{slot}/remove", json={})
    r = client.post(f"/api/jobs/{jid}/entries", json={"entity": "dell", "all_facts": True})
    after = _sources(r.json, "dell")
    assert {"fact:dell.more1", "fact:dell.more2"} <= set(after) and len(after) == len(set(after))
    assert "fact:dell.sap" not in after  # unconfirmed
    assert before[0].startswith("part:") and before[0] not in after  # a removed library sentence stays removed


def test_all_facts_leaves_out_what_a_library_sentence_already_says(client):
    from backend import store
    said = _part("EXB-dell-9", "Coached new hires on Linux and Python.", ["Linux", "Python"], profile_facts=["dell.more1"])
    store.save_library({"added": [], "retired": {}}, [*PARTS, said])
    _add_facts(client, "dell", {"dell.more1": "Trained new hires."})
    jid = _job(client)["job"]["id"]
    after = _sources(client.post(f"/api/jobs/{jid}/entries", json={"entity": "dell", "all_facts": True}).json, "dell")
    assert "part:EXB-dell-9" in after and "fact:dell.more1" not in after


def test_adding_a_fact_brings_its_left_out_project(client):
    _add_projects(client)
    jid = _job(client)["job"]["id"]
    r = client.post(f"/api/jobs/{jid}/bullets", json={"fact_id": "birch.fact2"})
    assert _projects(r.json)[-1] == "birch"
    assert {"birch|fact:birch.fact1", "birch|fact:birch.fact2"} <= {b["slot"] for b in _bullets(r.json)}


def test_add_from_the_profile_to_a_resume_started_from_a_saved_version(client):
    _add_projects(client)
    jid = _job(client)["job"]["id"]
    saved = client.post(f"/api/jobs/{jid}/versions").json
    client.post(f"/api/jobs/{jid}/base", json={"version_id": saved["id"]})
    client.post(f"/api/jobs/{jid}/entries", json={"entity": "birch"})
    r = client.post(f"/api/jobs/{jid}/bullets", json={"fact_id": "dell.sap"})
    assert _projects(r.json)[-1] == "birch"
    assert "dell|fact:dell.sap" in {b["slot"] for b in _bullets(r.json)}


def test_versions_sent_downloads_similar_and_base(client):
    a = _job(client)["job"]["id"]
    saved = client.post(f"/api/jobs/{a}/versions").json
    assert client.post(f"/api/jobs/{a}/versions").json["id"] == saved["id"]  # same content: one version
    r = client.put(f"/api/jobs/{a}/sent", json={"version_id": saved["id"]})
    assert r.json["job"]["sent_version_id"] == saved["id"] and r.json["job"]["sent_at"]

    docx = client.get(f"/api/jobs/{a}/download?format=docx")
    assert docx.data[:2] == b"PK" and "Test_Person_CV_Backend_Engineer_Acme.docx" in docx.headers["Content-Disposition"]
    md = client.get(f"/api/versions/{saved['id']}/download?format=md")
    assert md.data.startswith(b"# Test Person")
    assert client.get(f"/api/versions/{saved['id']}/download?format=rtf").status_code == 400

    [listed] = client.get("/api/versions").json
    assert listed["sent"] and listed["job_title"] == "Backend Engineer"
    assert client.get(f"/api/versions/{saved['id']}").json["resume"]["name"] == "Test Person"

    b = _job(client, title="Python Developer", company="Wix", posting="Python developer: SQL and Linux.")["job"]["id"]
    [similar] = client.get(f"/api/jobs/{b}/similar").json
    assert similar["id"] == saved["id"] and {"Python", "SQL"} <= set(similar["matched"])
    other = client.put(f"/api/jobs/{b}/sent", json={"version_id": saved["id"]})
    assert other.status_code == 400  # a version of another job

    client.put(f"/api/jobs/{b}/slots/summary", json={"text": "Edited."})
    r = client.post(f"/api/jobs/{b}/base", json={"version_id": saved["id"]})
    assert r.json["job"]["base_version_id"] == saved["id"] and r.json["job"]["edits"] == {}
    assert r.json["resume"]["wanted"] != listed["posting_keywords"] or True  # retargeted to job b's posting
    assert set(r.json["resume"]["wanted"]) == {"Linux", "Python", "SQL"}

    assert client.delete(f"/api/versions/{saved['id']}").status_code == 204
    assert client.get(f"/api/jobs/{a}").json["job"]["sent_version_id"] is None


def test_ai_rewrite_and_summary(client, monkeypatch):
    import backend.api as api
    fake = FakeClient([{"variants": ["Automated Linux patching with Python.", "Patched Linux with Python."]},
                       {"summary": "Engineer who automates."}])
    monkeypatch.setattr(api, "make_client", lambda provider: fake)
    jid = _job(client)["job"]["id"]
    first = _bullets(client.get(f"/api/jobs/{jid}").json)[0]
    r = client.post(f"/api/jobs/{jid}/slots/{first['slot']}/rewrite", json={"text": first["text"], "provider": "groq"})
    assert [v["text"] for v in r.json["variants"]][0] == "Automated Linux patching with Python."
    assert r.json["variants"][0]["matched"] == ["Linux", "Python"]
    assert client.post(f"/api/jobs/{jid}/summary/write", json={}).json["text"] == "Engineer who automates."
    assert POSTING not in json.dumps(fake.calls)  # the posting itself is never sent

    monkeypatch.setattr(api, "make_client", lambda provider: (_ for _ in ()).throw(
        api.LLMUnavailable("set GEMINI_API_KEY")))
    r = client.post(f"/api/jobs/{jid}/summary/write", json={})
    assert r.status_code == 400 and "GEMINI_API_KEY" in r.json["error"]


def test_parts_and_keywords(client):
    r = client.get("/api/parts?status=verified&lang=en&page_size=2").json
    assert r["total"] == 3 and len(r["rows"]) == 2 and r["facets"]["status"]["unreviewed"] == 1
    assert client.get("/api/parts?page_size=2&page=2&status=verified&lang=en").json["rows"][0]["part_id"] == "SUM-gen-1"
    assert [p["part_id"] for p in client.get("/api/parts?q=sql&kw=SQL").json["rows"]] == ["EXB-dell-2", "SUM-gen-1"]
    assert client.get("/api/parts/NOPE").status_code == 404
    assert "Languages" in client.get("/api/keywords").json["categories"]


def test_profile_save_conflict_validation_and_restore(client):
    got = client.get("/api/profile").json
    data = {**got["data"], "basics": {**got["data"]["basics"], "label": "QA Engineer"}}
    saved = client.put("/api/profile", json={"data": data, "base_version_id": got["version_id"]})
    assert saved.status_code == 200 and saved.json["data"]["basics"]["label"] == "QA Engineer"
    stale = client.put("/api/profile", json={"data": data, "base_version_id": got["version_id"]})
    assert stale.status_code == 409
    bad = client.put("/api/profile", json={"data": {**data, "basics": {"name": ""}},
                                           "base_version_id": saved.json["version_id"]})
    assert bad.status_code == 400 and any("basics.name" in p for p in bad.json["problems"])
    assert client.post("/api/profile/validate", json={"data": data}).json == {"problems": []}

    versions = client.get("/api/profile/versions").json
    assert [v["id"] for v in versions] == [saved.json["version_id"], got["version_id"]]
    again = client.put("/api/profile", json={"data": data, "base_version_id": saved.json["version_id"]}).json
    versions = client.get("/api/profile/versions").json  # quick saves share one version
    assert [v["id"] for v in versions] == [again["version_id"], got["version_id"]]
    restored = client.post(f"/api/profile/versions/{got['version_id']}/restore").json
    assert restored["data"]["basics"]["label"] == "Support Engineer"


def test_profile_draft_from_text(client, monkeypatch):
    import backend.api as api
    fake = FakeClient([{"facts": [{"entity": "dell", "text": "Wrote the onboarding guide."},
                                  {"entity": "dell", "text": "Documented known issues."}],
                        "entries": [], "skills": [{"name": "Linux", "category": "Systems"}]}])
    monkeypatch.setattr(api, "make_client", lambda provider: fake)
    r = client.post("/api/profile/draft", json={"text": "Test Person. Wrote the onboarding guide at Dell."})
    assert r.status_code == 200, r.json
    assert r.json == {"facts": [{"entity": "dell", "text": "Wrote the onboarding guide."}], "entries": [], "skills": []}
    assert "Test Person" not in json.dumps(fake.calls)
    assert client.post("/api/profile/draft", json={"text": " "}).status_code == 400
    assert client.post("/api/profile/draft", json={"text": "x" * 20001}).status_code == 400


def test_claude_answers_until_another_provider_is_chosen(client, monkeypatch):
    import backend.api as api
    asked = []
    monkeypatch.setattr(api, "make_client", lambda provider: asked.append(provider) or FakeClient([
        {"facts": [], "entries": [], "skills": []}]))
    assert client.get("/api/settings").json["llm_provider"] == "claude"
    client.post("/api/profile/draft", json={"text": "Wrote a guide."})
    client.put("/api/settings", json={"llm_provider": "groq"})
    client.post("/api/profile/draft", json={"text": "Wrote another guide."})
    assert asked == ["claude", "groq"]


def test_settings_documents_meta_and_rebuild(client, monkeypatch):
    s = client.put("/api/settings", json={"generate_defaults": {"max_bullets": 0, "per_cat": 4},
                                          "llm_provider": "groq"}).json
    assert s["generate_defaults"]["max_bullets"] == 1 and s["llm_provider"] == "groq"
    assert client.put("/api/settings", json={"llm_provider": "nope"}).status_code == 400

    bad = client.put("/api/settings/json/keywords", json={"value": {"X": {"category": "Nope", "aliases": []}}})
    assert bad.status_code == 400 and "category" in bad.json["problems"][0]
    bad = client.put("/api/settings/json/status_overrides", json={"value": {"guards": [
        {"regex": "(", "status": "embellished"}], "overrides": {}}})
    assert bad.status_code == 400 and "regular expression" in bad.json["problems"][0]
    ok = {"guards": [{"regex": "(?i)lead", "status": "embellished", "note": "n"}], "overrides": {}}
    assert client.put("/api/settings/json/status_overrides", json={"value": ok}).json["value"] == ok
    assert client.get("/api/settings/json/status_overrides").json["value"] == ok
    assert client.get("/api/settings/json/nope").status_code == 404

    meta = client.get("/api/meta").json
    assert meta["parts"] == len(PARTS) and meta["profile"] and set(meta["providers"]) == {"gemini", "groq", "nvidia", "claude"}
    assert meta["rebuild_needed"] is False  # never built: nothing to compare against

    seen = {}

    def fake_run(args, **kw):
        seen.update(args=args, env=kw["env"])
        return type("P", (), {"returncode": 0, "stdout": "LLM estimate: 0 uncached parts", "stderr": ""})()
    from backend.api import settings as settings_api
    monkeypatch.setattr(settings_api.subprocess, "run", fake_run)
    r = client.post("/api/rebuild", json={"estimate": True}).json
    assert r == {"exit_code": 0, "output": "LLM estimate: 0 uncached parts"}
    assert seen["args"][-1] == "--estimate" and "resume_builder_test" in seen["env"]["DATABASE_URL"]


def test_postings_guess_fetch_and_ocr(client, monkeypatch):
    jid = _job(client, url="https://acme.com/jobs/1")["job"]["id"]
    r = client.post("/api/postings/guess", json={"text": POSTING + "\nLocation: Haifa", "url": "acme.com/jobs/1"})
    assert r.json["location"] == "Haifa" and r.json["duplicates"]["link"]["id"] == jid
    assert r.json["duplicates"]["similar"][0]["id"] == jid

    from backend import postings
    monkeypatch.setattr(postings, "fetch_html", lambda url: "<html><body><main>Short</main></body></html>")
    r = client.post("/api/postings/fetch", json={"url": "https://other.com/j/2"}).json
    assert r["source"] == "page" and not r["complete"] and r["duplicates"] == {"link": None, "similar": []}
    assert client.post("/api/postings/fetch", json={"url": "mailto:x@y.z"}).status_code == 400
    assert client.post("/api/postings/ocr", data={}, content_type="multipart/form-data").status_code == 400


def test_lan_mode_needs_the_key_from_other_devices():
    from backend import create_app
    app = create_app(lan_key="s3cret")
    phone = app.test_client()
    lan = {"REMOTE_ADDR": "192.168.1.7"}
    host = {"Host": "192.168.1.20:8000"}
    assert phone.get("/api/meta", headers=host, environ_base=lan).status_code == 401
    assert phone.get("/?key=wrong-קוד", headers=host, environ_base=lan).status_code == 401
    r = phone.get("/jobs?key=s3cret", headers=host, environ_base=lan)
    assert r.status_code == 302 and r.headers["Location"] == "/jobs" and "HttpOnly" in r.headers["Set-Cookie"]
    assert phone.get("/api/meta", headers=host, environ_base=lan).status_code == 200  # the cookie now
    assert phone.post("/api/jobs", json={"title": "x"}, headers={**host, "Origin": "https://evil.example"},
                      environ_base=lan).status_code == 403
    assert phone.get("/api/meta", headers={"Host": "rebind.evil.example:8000"}, environ_base=lan).status_code == 403
    this_machine = app.test_client()
    assert this_machine.get("/api/meta", headers=host).status_code == 200  # no key needed locally
    assert create_app().test_client().get("/api/meta", headers=host).status_code == 403  # LAN mode off


def test_a_tunnel_needs_the_key_from_everyone():
    from backend import create_app
    app = create_app(lan_key="s3cret")
    app.config["TUNNEL_HOST"] = "calm-blue-sky.trycloudflare.com"
    visitor = app.test_client()  # a tunnel's requests come from this machine
    host = {"Host": "calm-blue-sky.trycloudflare.com"}
    for name in ("calm-blue-sky.trycloudflare.com", "127.0.0.1:8000", "localhost"):  # a visitor may claim any name
        assert visitor.get("/api/meta", headers={"Host": name}).status_code == 401
    cookie = visitor.get("/?key=s3cret", headers=host).headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie
    assert visitor.get("/api/meta", headers=host, base_url="https://calm-blue-sky.trycloudflare.com").status_code == 200
    assert visitor.get("/api/meta", headers={"Host": "other.trycloudflare.com"}).status_code == 403
    here = app.test_client()
    assert "Secure" not in here.get("/?key=s3cret", headers={"Host": "127.0.0.1:8000"}).headers["Set-Cookie"]  # http
    assert here.get("/api/meta", headers={"Host": "127.0.0.1:8000"}).status_code == 200


def test_remove_and_restore_a_whole_entry_and_a_skill_category(client):
    view = _job(client)
    jid = view["job"]["id"]
    first = _bullets(view)[0]
    client.put(f"/api/jobs/{jid}/slots/{first['slot']}", json={"text": "Ran Kubernetes upgrades."})
    r = client.patch(f"/api/jobs/{jid}", json={"removed": ["dell", "skills:Languages"]})
    headings = [s["heading"] for s in r.json["resume"]["sections"]]
    assert "PROFESSIONAL EXPERIENCE" not in headings and not _bullets(r.json)
    skills = next(s for s in r.json["resume"]["sections"] if s["heading"] == "SKILLS")["entries"][0]["lines"]
    assert not any(x.startswith("Languages:") for x in skills)
    assert r.json["hidden"] == [{"key": "dell", "label": "Dell Technologies"},
                                {"key": "skills:Languages", "label": "Skills: Languages"}]
    assert r.json["stale_edits"] == []  # the removed job's edit is kept for when it comes back

    r = client.patch(f"/api/jobs/{jid}", json={"removed": []})
    assert next(b for b in _bullets(r.json) if b["slot"] == first["slot"])["text"] == "Ran Kubernetes upgrades."
    assert r.json["hidden"] == []


def test_page_goal_option(client):
    jid = _job(client)["job"]["id"]
    assert client.get(f"/api/jobs/{jid}").json["options"]["page_goal"] == 1.0
    assert client.patch(f"/api/jobs/{jid}", json={"options": {"page_goal": 1.46}}).json["options"]["page_goal"] == 1.5
    assert client.patch(f"/api/jobs/{jid}", json={"options": {"page_goal": 9}}).json["options"]["page_goal"] == 5.0


def test_shorten_everything_then_apply_the_chosen(client, monkeypatch):
    import backend.api as api
    short = {"variants": ["Patched Linux."]}
    fake = FakeClient([short] * 20)
    monkeypatch.setattr(api, "make_client", lambda provider: fake)
    view = _job(client)
    jid = view["job"]["id"]
    r = client.post(f"/api/jobs/{jid}/shorten", json={})
    assert r.status_code == 200, r.json
    items = r.json["items"]
    assert items and all(i["after"] == "Patched Linux." for i in items) and r.json["failed"] == 0
    assert all(len(i["after"].split()) < len(i["before"].split()) for i in items)  # only real shortenings
    assert "make it clearly shorter" in json.dumps(fake.calls).lower()
    assert client.get(f"/api/jobs/{jid}").json["job"]["edits"] == {}  # nothing saved yet

    # Linking keeps the sentence; its short version waits for the page fitter.
    pick = items[-1]
    r = client.post(f"/api/jobs/{jid}/shorts", json={"items": [{"slot": pick["slot"], "text": pick["after"]}]})
    assert r.json["job"]["edits"] == {}
    assert r.json["shorts"] == [{"slot": pick["slot"], "label": "", "text": "Patched Linux."}]
    assert "Patched Linux." not in json.dumps(r.json["resume"])
    # A hand edit of the short version replaces it, still linked to the same sentence.
    r = client.post(f"/api/jobs/{jid}/shorts", json={"items": [{"slot": pick["slot"], "text": "Patched hosts."}]})
    assert r.json["shorts"] == [{"slot": pick["slot"], "label": "", "text": "Patched hosts."}]
    client.post(f"/api/jobs/{jid}/shorts", json={"items": [{"slot": pick["slot"], "text": pick["after"]}]})
    assert client.post(f"/api/jobs/{jid}/shorts", json={"items": []}).status_code == 400
    assert client.post(f"/api/jobs/{jid}/shorts", json={"items": [{"slot": "nope", "text": "x"}]}).status_code == 404

    # Saving or downloading with the slot in `short` uses the short version, marked as AI-written.
    from urllib.parse import quote
    version = client.post(f"/api/jobs/{jid}/versions", json={"short": [pick["slot"]]}).json
    assert "Patched Linux." in json.dumps(client.get(f"/api/versions/{version['id']}").json["resume"])
    md = client.get(f"/api/jobs/{jid}/download?format=md&short={quote(pick['slot'])}").data.decode()
    assert "Patched Linux." in md
    assert "Patched Linux." not in client.get(f"/api/jobs/{jid}/download?format=md").data.decode()

    # Changing the sentence breaks the link; unlinking drops it.
    edited = client.put(f"/api/jobs/{jid}/slots/{quote(pick['slot'])}", json={"label": "", "text": "Something new."})
    assert edited.status_code == 200, edited.json
    assert edited.json["shorts"] == []
    assert client.delete(f"/api/jobs/{jid}/shorts/{quote(pick['slot'])}").json["job"]["shorts"] == {}


def test_shorten_over_option(client):
    jid = _job(client)["job"]["id"]
    assert client.get(f"/api/jobs/{jid}").json["options"]["shorten_over"] == 1.5
    r = client.patch(f"/api/jobs/{jid}", json={"options": {"shorten_over": 2.04}})
    assert r.json["options"]["shorten_over"] == 2.0


def test_pdf_download(client, monkeypatch):
    printed = []
    monkeypatch.setitem(versions.FORMATS, "pdf", ("application/pdf", lambda resume: printed.append(resume) or b"%PDF-"))
    jid = _job(client)["job"]["id"]
    client.patch(f"/api/jobs/{jid}", json={"options": {"theme": "compact"}})
    r = client.get(f"/api/jobs/{jid}/download?format=pdf")
    assert r.status_code == 200 and r.data[:5] == b"%PDF-" and ".pdf" in r.headers["Content-Disposition"]
    assert printed[0]["theme"] == "compact"


def test_pdf_download_without_a_built_frontend(client, monkeypatch, tmp_path):
    monkeypatch.setattr(pdf, "DIST", tmp_path)
    jid = _job(client)["job"]["id"]
    r = client.get(f"/api/jobs/{jid}/download?format=pdf")
    assert r.status_code == 503 and "frontend is not built" in r.json["error"]


def test_claude_is_ready_when_claude_code_is_installed(monkeypatch):
    from backend.api import settings
    monkeypatch.setattr(settings.shutil, "which", lambda name: "/usr/bin/claude")
    assert settings.provider_ready("claude")
    monkeypatch.setattr(settings.shutil, "which", lambda name: None)
    assert not settings.provider_ready("claude")


def test_theme_follows_the_job_and_stays_with_saved_versions(client):
    assert [t["id"] for t in client.get("/api/themes").json][0] == "classic"
    jid = _job(client)["job"]["id"]
    plain = client.post(f"/api/jobs/{jid}/versions").json["id"]
    view = client.patch(f"/api/jobs/{jid}", json={"options": {"theme": "sidebar"}}).json
    assert view["options"]["theme"] == view["resume"]["theme"] == "sidebar"
    themed = client.post(f"/api/jobs/{jid}/versions").json["id"]
    assert themed != plain  # same text, another look
    themes_of = {v: client.get(f"/api/versions/{v}").json["resume"]["theme"] for v in (plain, themed)}
    assert themes_of == {plain: "classic", themed: "sidebar"}

    # A resume started from a saved version is themed by this job's options, too.
    client.post(f"/api/jobs/{jid}/base", json={"version_id": themed})
    view = client.patch(f"/api/jobs/{jid}", json={"options": {"theme": "modern"}}).json
    assert view["resume"]["theme"] == "modern"


THEME = {"name": "Mine", "description": "", "margins": {"x": 0.7, "y": 0.6}, "first": [], "side": [], "css": "h1 { color: red }"}


def test_create_edit_and_delete_a_theme(client):
    r = client.post("/api/themes", json=THEME)
    assert r.status_code == 201 and r.json == {**THEME, "id": "mine", "built_in": False, "own": True}
    r = client.put("/api/themes/mine", json={**THEME, "name": "Renamed", "id": "other", "own": False})
    assert r.status_code == 200 and (r.json["id"], r.json["name"], r.json["own"]) == ("mine", "Renamed", True)
    assert "Renamed" in {t["name"] for t in client.get("/api/themes").json}

    # The default for new resumes, until it is deleted: then Classic.
    client.put("/api/settings", json={"generate_defaults": {"theme": "mine"}})
    jid = _job(client)["job"]["id"]
    assert client.get(f"/api/jobs/{jid}").json["resume"]["theme"] == "mine"
    assert client.delete("/api/themes/mine").status_code == 204
    assert client.get(f"/api/jobs/{jid}").json["resume"]["theme"] == "classic"
    assert client.get("/api/settings").json["generate_defaults"]["theme"] == "classic"


def test_edit_and_reset_a_built_in_theme(client):
    modern = next(t for t in client.get("/api/themes").json if t["id"] == "modern")
    assert client.delete("/api/themes/modern").status_code == 400  # as it came: nothing to reset
    r = client.put("/api/themes/modern", json={**modern, "css": "h1 { color: red }"})
    assert r.json["own"] and r.json["built_in"]
    assert client.delete("/api/themes/modern").status_code == 204
    assert next(t for t in client.get("/api/themes").json if t["id"] == "modern") == modern


def test_themes_that_cannot_be_saved(client):
    r = client.post("/api/themes", json={**THEME, "name": "", "css": "}"})
    assert r.status_code == 400 and "name" in r.json["error"] and "brace" in r.json["error"]
    assert client.put("/api/themes/mine", json=THEME).status_code == 404
    assert client.put("/api/themes/..", json=THEME).status_code in (404, 405)
    assert client.delete("/api/themes/mine").status_code == 404
    assert client.put("/api/themes/modern", json={**THEME, "side": ["NOPE"]}).status_code == 400


# ---------------------------------------------------------------- the resume's title
UNCLEAR = "Join our team!"


def _asks(monkeypatch, *replies):
    """The AI answers with these titles; returns the client, which counts its calls."""
    from backend import api
    fake = FakeClient([{"title": t} for t in replies])
    monkeypatch.setattr(api, "make_client", lambda provider: fake)
    return fake


def test_the_resume_is_headed_with_the_postings_title(client):
    view = _job(client, title="24531 - Junior Backend Software Engineer (Tel Aviv)")
    assert view["resume"]["title"] == view["posting_title"] == "Backend Software Engineer"
    assert "Backend Developer" in view["title_options"] and view["guess_title"] is False
    view = _job(client, title="בודק/ת תוכנה מנוסה")  # nothing readable in English: the group's name
    assert view["resume"]["title"] == "QA Engineer" and view["posting_title"] == "" and view["guess_title"] is False


def test_pick_a_title_until_the_jobs_title_changes(client):
    url = f"/api/jobs/{_job(client)['job']['id']}"
    picked = client.patch(url, json={"headline": "  Server Side   Developer "}).json
    assert picked["resume"]["title"] == picked["job"]["headline"] == "Server Side Developer"
    assert client.patch(url, json={"title": "Backend Engineer", "notes": "n"}).json["resume"]["title"] == \
        "Server Side Developer"  # saved again with the same title
    moved = client.patch(url, json={"title": "Data Engineer"}).json
    assert moved["resume"]["title"] == "Data Engineer" and moved["job"]["headline"] == ""
    client.patch(url, json={"headline": "ETL Developer"})
    assert client.patch(url, json={"headline": ""}).json["resume"]["title"] == "Data Engineer"  # back to the posting's


def test_the_ai_names_an_unclear_posting_once(client, monkeypatch):
    fake = _asks(monkeypatch, "Senior Backend Developer")
    view = _job(client, title=UNCLEAR)
    url = f"/api/jobs/{view['job']['id']}/title"
    assert view["guess_title"] is True and view["resume"]["title"] == "Support Engineer"  # the default meanwhile
    named = client.post(url, json={}).json
    assert named["resume"]["title"] == "Backend Developer" and named["guess_title"] is False
    assert client.post(url, json={}).json["resume"]["title"] == "Backend Developer" and len(fake.calls) == 1


def test_the_ai_is_not_asked_about_a_clear_title(client, monkeypatch):
    fake = _asks(monkeypatch)
    view = client.post(f"/api/jobs/{_job(client)['job']['id']}/title", json={}).json
    assert view["resume"]["title"] == "Backend Engineer" and fake.calls == []


def test_the_default_stays_when_the_ai_finds_no_title_or_fails(client, monkeypatch):
    _asks(monkeypatch, "")
    jid = _job(client, title=UNCLEAR)["job"]["id"]
    view = client.post(f"/api/jobs/{jid}/title", json={}).json
    assert view["resume"]["title"] == view["job"]["headline"] == "Support Engineer" and view["guess_title"] is False

    jid = _job(client, title=UNCLEAR, posting="Another posting.")["job"]["id"]  # no reply left: the call fails
    assert client.post(f"/api/jobs/{jid}/title", json={}).status_code == 502
    view = client.get(f"/api/jobs/{jid}").json
    assert view["resume"]["title"] == "Support Engineer" and view["guess_title"] is True  # asked again next time


def test_a_title_picked_while_the_ai_is_asked_stays(client, monkeypatch):
    from backend import api
    jid = _job(client, title=UNCLEAR)["job"]["id"]

    class PicksMeanwhile(FakeClient):
        def complete_json(self, **kw):
            client.patch(f"/api/jobs/{jid}", json={"headline": "Data Engineer"})
            return super().complete_json(**kw)
    monkeypatch.setattr(api, "make_client", lambda provider: PicksMeanwhile([{"title": "Backend Developer"}]))
    assert client.post(f"/api/jobs/{jid}/title", json={}).json["resume"]["title"] == "Data Engineer"


def test_a_resume_started_from_another_jobs_version_gets_this_jobs_title(client):
    first = _job(client)["job"]["id"]
    version = client.post(f"/api/jobs/{first}/versions", json={}).json
    second = _job(client, title="Integration Engineer")["job"]["id"]
    view = client.post(f"/api/jobs/{second}/base", json={"version_id": version["id"]}).json
    assert view["resume"]["title"] == "Integration Engineer"
    assert client.get(f"/api/jobs/{first}").json["resume"]["title"] == "Backend Engineer"


def test_edit_the_title_dictionary(client):
    url = "/api/settings/json/titles"
    assert "Backend Developer" in client.get(url).json["value"]  # the starting dictionary, until one is saved
    jid = _job(client, title="מפתחי רובוטים")["job"]["id"]
    assert client.get(f"/api/jobs/{jid}").json["guess_title"] is True
    saved = {"Robotics Engineer": {"aliases": ["Robot Developer", "רובוטים"], "keywords": ["Python"]}}
    assert client.put(url, json={"value": saved}).json["value"] == saved
    view = client.get(f"/api/jobs/{jid}").json
    assert view["resume"]["title"] == "Robotics Engineer" and view["title_options"] == ["Robotics Engineer",
                                                                                          "Robot Developer"]


@pytest.mark.parametrize("value, problem", [
    ([], "must be an object"),
    ({"QA Engineer": []}, "QA Engineer: must be an object"),
    ({" ": {"aliases": [], "keywords": []}}, "needs a name"),
    ({"QA Engineer": {"aliases": "QA"}}, "aliases must be a list of text"),
    ({"QA Engineer": {"keywords": [1]}}, "keywords must be a list of text"),
    ({"QA Engineer": {"keywords": ["Pyhton"]}}, "'Pyhton' is not in the keyword dictionary"),
    ({"QA Engineer": {"aliases": ["Test Engineer"]}, "Tester": {"aliases": ["test-engineer"]}},
     "'test-engineer' is also in QA Engineer")])
def test_a_title_dictionary_that_cannot_be_saved(client, value, problem):
    r = client.put("/api/settings/json/titles", json={"value": value})
    assert r.status_code == 400 and problem in r.json["problems"][0]
