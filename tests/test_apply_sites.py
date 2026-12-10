"""Which recipe runs a form page, and when a site is trusted to submit on its own (no browser)."""
from backend import store
from backend.apply import sites
from backend.apply.sites import GENERIC, Recipe, is_trusted, pick_recipe, trust

RECORDED = [{"key": "recorded:acme", "name": "Acme careers", "pattern": "stub.example/careers/*", "steps": [],
             "submit_step": 0, "created_at": "2026-12-10T00:00:00"}]


class Stub(Recipe):
    key, name = "stub", "Stub site"

    def matches(self, url):
        return "stub.example" in url


def test_pick_order(monkeypatch):
    monkeypatch.setattr(sites, "BUILTIN", [Stub()])
    assert pick_recipe("https://stub.example/careers/1", RECORDED).key == "recorded:acme"
    assert pick_recipe("https://stub.example/jobs/1", RECORDED).key == "stub"
    assert pick_recipe("https://other.example/jobs/1", RECORDED) is GENERIC
    assert pick_recipe("https://stub.example/careers/1", RECORDED, forced="generic") is GENERIC
    assert pick_recipe("https://other.example/jobs/1", RECORDED, forced="stub").key == "stub"
    assert pick_recipe("https://other.example/jobs/1", RECORDED, forced="recorded:acme").key == "recorded:acme"
    assert pick_recipe("https://stub.example/jobs/1", RECORDED, forced="recorded:gone").key == "stub"


def test_recorded_pattern_without_scheme():
    pattern = lambda p: [dict(RECORDED[0], pattern=p)]  # noqa: E731
    assert pick_recipe("https://www.acme.com/careers/42?src=x", pattern("www.acme.com/careers/*")).key == "recorded:acme"
    assert pick_recipe("http://www.acme.com/careers/42", pattern("www.acme.com/careers/*")).key == "recorded:acme"
    assert pick_recipe("https://WWW.Acme.com/careers/42", pattern("https://www.acme.com/careers/*")).key == \
        "recorded:acme"
    assert pick_recipe("https://acme.com/careers/42", pattern("www.acme.com/careers/*")) is GENERIC


def test_trust(db):
    assert not is_trusted("greenhouse", sites.load())
    trust("greenhouse")
    trust("generic")
    doc = store.get_doc("recipes")
    assert is_trusted("greenhouse", doc) and not is_trusted("lever", doc) and not is_trusted("generic", doc)
    assert doc["recorded"] == [] and doc["trusted"]["greenhouse"] == 1


def test_confirmation_must_be_new_after_submit():
    from backend.apply.sites.generic import confirmed
    form = "Apply below. Thank you for your interest in Acme!"
    assert not confirmed(form, before=form)
    assert confirmed(form + "\nThank you for applying!", before=form)
    assert confirmed("Your application has been submitted.") and confirmed("תודה על הגשת המועמדות")
    assert not confirmed("Submit application")
