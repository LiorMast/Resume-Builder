"""backend/store.py and backend/cli.py against a real Postgres (skipped when it is not running)."""
import datetime as dt
import json

import pytest

from tests.profile_fixture import mini_profile
from tests.test_profile_edit import full_profile
from tools.library import CSV_COLUMNS, new_part

pytestmark = pytest.mark.usefixtures("db")


@pytest.fixture
def store():
    from backend import store
    return store


def _part(pid, text, **kw):
    return {**{k: "" for k in CSV_COLUMNS}, "part_id": pid, "section": "exp_bullet", "entity": "dell", "text": text,
            "lang": "en", "status": "verified", "keywords": ["Linux"], "profile_facts": [], "tracks": ["qa"],
            "sources": ["a.docx"], "uses": 1, **kw}


def test_profile_versions_stale_check_and_order(store):
    assert store.get_profile() == (None, None)
    first = store.save_profile(full_profile(), None, today=dt.date(2026, 11, 26))
    version, data = store.get_profile()
    assert version == first and data["meta"]["lastModified"] == "2026-11-26"
    assert list(data) == list(full_profile())  # key order survives (JSON, not JSONB)
    with pytest.raises(store.StaleProfile):
        store.save_profile(full_profile(), None)
    second = store.save_profile({**full_profile(), "basics": {"name": "Other"}}, first)
    assert [v["id"] for v in store.profile_versions_list()] == [second, first]
    assert store.profile_version(first)["basics"]["name"] == "Test Person"
    with pytest.raises(ValueError, match="basics.name"):
        store.save_profile({**full_profile(), "basics": {"name": ""}}, second)


def test_profile_versions_are_pruned(store, monkeypatch):
    monkeypatch.setattr(store, "KEEP_PROFILE_VERSIONS", 3)
    version = None
    for _ in range(5):
        version = store.save_profile(full_profile(), version)
    assert len(store.profile_versions_list()) == 3 and store.get_profile()[0] == version


def _age(store, version_id, minutes):
    from sqlalchemy import update

    from backend.db import profile_versions
    with store.engine().begin() as c:
        c.execute(update(profile_versions).where(profile_versions.c.id == version_id)
                  .values(saved_at=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=minutes)))


def test_quick_saves_keep_a_checkpoint_every_ten_minutes(store):
    ten = dt.timedelta(minutes=10)
    before = store.save_profile(full_profile(), None)
    _age(store, before, 60)
    first = store.save_profile(full_profile(), before, merge_within=ten)
    second = store.save_profile(full_profile(), first, merge_within=ten)
    third = store.save_profile(full_profile(), second, merge_within=ten)
    assert [v["id"] for v in store.profile_versions_list()] == [third, first, before]
    _age(store, first, 11)
    fourth = store.save_profile(full_profile(), third, merge_within=ten)
    fifth = store.save_profile(full_profile(), fourth, merge_within=ten)
    assert [v["id"] for v in store.profile_versions_list()] == [fifth, third, first, before]


def test_saves_without_merge_window_keep_every_version(store):
    first = store.save_profile(full_profile(), None)
    second = store.save_profile(full_profile(), first)
    third = store.save_profile(full_profile(), second)
    assert [v["id"] for v in store.profile_versions_list()] == [third, second, first]


def test_documents_and_revision(store):
    assert store.get_doc("generate_defaults", {"x": 1}) == {"x": 1}
    rev = store.revision()
    store.put_doc("generate_defaults", {"max_bullets": 2})
    assert store.revision() == rev  # not part of the cached data
    store.put_doc("keywords", {"Linux": {"category": "Systems & Networking", "aliases": ["Linux"]}})
    assert store.revision() == rev + 1
    assert [k.name for k in store.data().keywords] == ["Linux"]
    assert set(store.doc_times()) >= {"generate_defaults", "keywords", "revision"}


def test_library_save_and_cached_data(store):
    custom = {"added": [], "retired": {}}
    rows = [_part("EXB-dell-1", "Patched Linux."), _part("EXB-dell-2", "שורה; עם נקודה-פסיק\nושורה", lang="he")]
    store.save_library(custom, rows)
    assert store.load_parts() == rows
    assert store.get_doc("custom_parts") == custom
    assert store.data().by_id["EXB-dell-2"]["text"].endswith("ושורה")


def test_pg_cache(store):
    cache = store.PgCache()
    assert cache.get("k") is None and "k" not in cache
    cache.put("k", {"v": 1})
    cache.put("k", {"v": 2})
    again = store.PgCache()
    assert again.get("k") == {"v": 2} and "k" in again


def test_jobs_links_versions(store):
    link = {"url": "https://www.linkedin.com/jobs/view/1/?trk=x", "normalized_url": "linkedin.com/jobs/view/1",
            "host": "linkedin.com"}
    job = store.create_job(link, title="Backend Engineer", company="Acme", posting="Python and SQL")
    with pytest.raises(store.LinkTaken) as taken:
        store.create_job(link, title="Again")
    assert taken.value.job_id == job and store.job_for_link(link["normalized_url"]) == job
    with pytest.raises(ValueError, match="unknown job fields"):
        store.update_job(job, salary=1)

    other = store.create_job(title="QA", posting="Selenium")
    store.add_link(other, "https://acme.com/jobs/2", "acme.com/jobs/2", "acme.com")
    with pytest.raises(store.LinkTaken):
        store.add_link(job, "https://acme.com/jobs/2", "acme.com/jobs/2", "acme.com")

    record = {"id": "abc", "title": "Backend Engineer", "posting": "Python and SQL", "posting_keywords": ["Python"],
              "resume": {"name": "Test"}, "saved_at": "2026-11-30T10:00:00+00:00"}
    v1 = store.save_version(job, record)
    assert store.save_version(job, {**record, "saved_at": None})["id"] == v1["id"]  # same content: one row
    store.update_job(job, sent_version_id=v1["id"], sent_at=dt.datetime.now(dt.UTC), notes="Called Dana")

    jobs = {j["id"]: j for j in store.list_jobs()}
    assert jobs[job]["n_versions"] == 1 and jobs[job]["links"][0]["host"] == "linkedin.com"
    assert [j["id"] for j in store.list_jobs()] == [other, job]  # newest first
    [listed] = store.list_versions()
    assert listed["job_title"] == "Backend Engineer" and listed["sent"] and listed["link"] == link["url"]
    assert store.list_versions(exclude_job=job) == []
    assert store.list_versions(job_id=job, with_resume=True)[0]["resume"] == {"name": "Test"}

    store.delete_version(v1["id"])
    assert store.get_job(job)["sent_version_id"] is None  # the foreign key clears the pointer
    store.delete_job(job)
    assert store.get_job(job) is None and store.job_for_link(link["normalized_url"]) is None
    assert {p["id"] for p in store.job_postings()} == {other}


def test_import_export_round_trip(store, tmp_path):
    from backend.cli import export_files, import_files
    from tools.library import write_part_dicts
    comp, prof = tmp_path / "in" / "components", tmp_path / "in" / "profile"
    comp.mkdir(parents=True)
    (prof / "backups").mkdir(parents=True)
    profile = {**full_profile(), "basics": {"name": "Test Person"}}
    (prof / "test_person_profile.json").write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
    (prof / "backups" / "test_person_profile-1.json").write_text(json.dumps(mini_profile()), encoding="utf-8")
    write_part_dicts([_part("EXB-dell-1", "Patched Linux.")], comp / "resume_parts.csv")
    (comp / "keywords.json").write_text(json.dumps({"Linux": {"category": "Systems & Networking",
                                                              "aliases": ["Linux", "לינוקס"]}},
                                                   indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (comp / "titles.json").write_text(json.dumps({"QA Engineer": {"aliases": ["בודק תוכנה"], "keywords": ["Linux"]}},
                                                 indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    added = new_part("exp_bullet", "dell", "", "Patched Linux.", {"Linux"}, status="verified")
    (comp / "custom_parts.json").write_text(json.dumps({"added": [added], "retired": {}}, indent=2) + "\n",
                                            encoding="utf-8")
    (comp / "llm_cache.jsonl").write_text('{"key": "a", "value": 1}\n{"key": "a", "value": 2}\n', encoding="utf-8")
    import_files(comp, prof, echo=lambda *_: None)

    assert len(store.profile_versions_list()) == 2 and store.get_profile()[1] == profile
    out = tmp_path / "out"
    export_files(out, echo=lambda *_: None)
    for name in ("resume_parts.csv", "keywords.json", "titles.json", "custom_parts.json"):
        assert (out / "components" / name).read_bytes() == (comp / name).read_bytes(), name
    assert (out / "profile" / "test_person_profile.json").read_text(encoding="utf-8") == \
        (prof / "test_person_profile.json").read_text(encoding="utf-8")
    assert (out / "components" / "llm_cache.jsonl").read_text(encoding="utf-8") == '{"key": "a", "value": 2}\n'
