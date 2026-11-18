from tests.profile_fixture import mini_profile
from tools.llm import Verdict
from tools.parts import Row
from tools.status import compute_status

GUARDS = [
    {"regex": r"(?i)\b(over|more than)\s+\d+\+?\s+years", "status": "embellished", "note": "years overstated"},
    {"regex": r"2019\s*[-–]\s*2022", "sections": ["exp_header"], "entity": "dell", "status": "incorrect", "note": "dates"},
]


def row(text="Documented known issues", section="exp_bullet", entity="dell", keywords=(), pid="EXB-dell-1"):
    return Row(pid, section, entity, "", "", text, "en", 1, [], [], "", "", keywords=keywords)


def v(problem="none", facts=("dell.docs",), keywords=(), claim="documentation", note=""):
    return Verdict(list(facts), list(keywords), problem, claim, note)


def status(r, verdict, overrides=None):
    return compute_status(r, verdict, mini_profile(), GUARDS, overrides or {})


def test_status_mapping():
    assert status(row(), v())[0] == "verified"
    assert status(row(), v(facts=("dell.sap",)))[0] == "unconfirmed"
    assert status(row(keywords=("Kubernetes",)), v())[0] == "unconfirmed"
    assert status(row(keywords=("Linux", "Documentation")), v())[0] == "verified"
    assert status(row(), v(problem="overstated", note="x"))[:2] == ("embellished", "x")
    assert status(row(), v(problem="no_basis"))[0] == "unsupported"
    assert status(row(), v(problem="contradicts"))[0] == "incorrect"
    assert status(row(), None)[0] == "unreviewed"


def test_unconfirmed_note_names_the_reason():
    st, note, facts, _ = status(row(keywords=("Kubernetes",)), v(facts=("dell.sap",)))
    assert st == "unconfirmed" and "dell.sap" in note and "Kubernetes" in note and facts == ["dell.sap"]


def test_guard_raises_severity():
    assert status(row("Over 8 years of experience in support"), v())[0] == "embellished"
    assert status(row("Over 8 years of experience"), None)[0] == "embellished"
    assert status(row("2019-2022 | Support | Dell", section="exp_header"), v())[0] == "incorrect"
    assert status(row("2019-2022 | Support | Dell", section="exp_bullet"), v())[0] == "verified"
    assert status(row("Over 8 years", ), v(problem="contradicts"))[0] == "incorrect"


def test_override_wins():
    r = row("Over 8 years of experience")
    st, note, facts, _ = status(r, v(problem="no_basis"), {"EXB-dell-1": {"status": "verified", "note": "Lior confirmed"}})
    assert (st, note) == ("verified", "Lior confirmed")


def test_claim_group():
    assert status(row(), v(facts=("dell.docs", "dell.sap")))[3] == "dell.docs"
    assert status(row(), v(problem="no_basis", facts=(), claim="API Development!"))[3] == "dell:api-development"
    assert status(row(entity=""), v(problem="no_basis", facts=(), claim="Years of experience"))[3] == "gen:years-of-experience"
    assert status(row(), None)[3] == ""


def test_rejected_skill_makes_part_unsupported():
    st, note, _, _ = status(row(keywords=("Terraform", "Linux")), v())
    assert st == "unsupported" and "Terraform" in note
