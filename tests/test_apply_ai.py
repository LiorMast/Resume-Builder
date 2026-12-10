"""AI help with new form questions: mapping to bank fields, picking options, drafting answers — never private values."""
from backend.apply import ai, bank
from backend.apply.answers import resolve
from tests.fake_llm import FakeClient

PROFILE = {"basics": {"name": "Dana Levi", "email": "d@x.io", "phone": "050-1234567", "location": {"city": "Haifa"},
                      "profiles": [{"network": "LinkedIn", "url": "https://linkedin.com/in/dlevi"}]},
           "work": [{"id": "acme", "name": "Acme", "position": "Developer", "startDate": "2022",
                     "facts": [{"id": "acme.1", "text": "Built Python services for Dana Levi's team.",
                                "status": "verified"},
                               {"id": "acme.2", "text": "Unproven claim.", "status": "unconfirmed"}]}],
           "skillInventory": [{"name": "Python", "tier": "evidenced"}]}
FIELDS = [{**f, "confirmed": True,
           "value": {"salary_expectation": "23456", "english_level": "Fluent"}.get(f["key"], f["value"])}
          for f in bank.seed()]
JOB = {"title": "Backend Developer", "company": "Acme", "posting": "POSTING-MARKER Contact Dana Levi at d@x.io."}


def q(qid, label, kind="text", required=True, options=None):
    return {"id": qid, "label": label, "kind": kind, "required": required, "options": options or [], "name": "",
            "accept": "", "locator": ""}


def sent(client) -> str:
    """Every word the AI was sent: system prompts and messages, as raw text."""
    return "\n".join("\n".join([c["system"], *(m["content"] for m in c["messages"])]) for c in client.calls)


def test_map_then_take_bank_value():
    questions = [q("q1", "How can we reach you by telephone?")]
    client = FakeClient([{"matches": [{"qid": "q1", "field": "phone"}]}])
    out, msg = ai.complete(client, questions, resolve(questions, FIELDS, PROFILE), FIELDS, PROFILE, JOB)
    assert (out[0]["field"], out[0]["value"], out[0]["source"], out[0]["known"], msg) == (
        "phone", "050-1234567", "ai_mapped", False, "")
    assert '"phone"' in sent(client) and "Phone" in sent(client)


def test_private_values_never_reach_the_ai():
    questions = [q("q1", "How can we reach you by telephone?"),
                 q("q2", "Expected monthly salary range", kind="choice", options=["<15k", "15-25k", "25k+"]),
                 q("q3", "English level", kind="choice", options=["Basic", "Good", "Very good"]),
                 q("q4", "Why do you want to work at Acme?", kind="long_text")]
    client = FakeClient([
        {"matches": [{"qid": "q1", "field": "phone"}, {"qid": "q2", "field": "salary_expectation"},
                     {"qid": "q4", "field": "none"}]},
        {"picks": [{"qid": "q3", "option": "Very good"}]},
        {"answers": [{"qid": "q4", "value": "I like what Acme builds."}]}])
    out, msg = ai.complete(client, questions, resolve(questions, FIELDS, PROFILE), FIELDS, PROFILE, JOB)
    assert msg == "" and len(client.calls) == 3
    by = {a["qid"]: a for a in out}
    assert by["q2"]["source"] == "missing" and by["q2"]["field"] == "salary_expectation"  # sensitive: left for the user
    assert (by["q3"]["value"], by["q3"]["source"]) == ("Very good", "ai_option")
    assert (by["q4"]["value"], by["q4"]["source"], by["q4"]["known"]) == ("I like what Acme builds.", "ai_drafted", False)
    text = sent(client)
    for secret in ("Dana Levi", "d@x.io", "050-1234567", "0501234567", "23456", "dlevi"):
        assert secret not in text
    assert "Built Python services" in text and "Unproven claim" not in text and "POSTING-MARKER" in text


def test_pick_must_be_an_offered_option():
    questions = [q("q3", "English level", kind="choice", options=["Basic", "Good", "Very good"])]
    client = FakeClient([{"picks": [{"qid": "q3", "option": "Native"}]}])
    out, _ = ai.complete(client, questions, resolve(questions, FIELDS, PROFILE), FIELDS, PROFILE, JOB)
    assert (out[0]["source"], out[0]["value"]) == ("missing", "")


def test_draft_for_a_choice_must_be_an_option_and_empty_stays_missing():
    questions = [q("q1", "Have you led a team?", kind="choice", options=["Yes", "No"]), q("q2", "Your shoe size")]
    client = FakeClient([{"matches": [{"qid": "q1", "field": "none"}, {"qid": "q2", "field": "none"}]},
                         {"answers": [{"qid": "q1", "value": "Sometimes"}, {"qid": "q2", "value": ""}]}])
    out, _ = ai.complete(client, questions, resolve(questions, FIELDS, PROFILE), FIELDS, PROFILE, JOB)
    assert [a["source"] for a in out] == ["missing", "missing"]


def test_posting_only_sent_for_long_text():
    short = [q("q1", "Which team would you like to join?")]
    client = FakeClient([{"matches": [{"qid": "q1", "field": "none"}]}, {"answers": [{"qid": "q1", "value": "Backend"}]}])
    ai.complete(client, short, resolve(short, FIELDS, PROFILE), FIELDS, PROFILE, JOB)
    assert "POSTING-MARKER" not in sent(client) and "Backend Developer" in sent(client)


def test_optional_unknown_questions_get_no_ai():
    questions = [q("q1", "Anything else?", required=False)]
    client = FakeClient([])
    out, msg = ai.complete(client, questions, resolve(questions, FIELDS, PROFILE), FIELDS, PROFILE, JOB)
    assert client.calls == [] and out[0]["source"] == "blank" and msg == ""


def test_failure_keeps_answers_and_reports():
    questions = [q("q1", "How can we reach you by telephone?")]
    before = resolve(questions, FIELDS, PROFILE)
    out, msg = ai.complete(FakeClient([RuntimeError("quota")]), questions, before, FIELDS, PROFILE, JOB)
    assert out == before and "quota" in msg and msg.startswith("The AI could not help")


def test_no_client():
    questions = [q("q1", "How can we reach you by telephone?")]
    before = resolve(questions, FIELDS, PROFILE)
    out, msg = ai.complete(None, questions, before, FIELDS, PROFILE, JOB)
    assert out == before and msg.startswith("The AI provider is not set up")


def test_nothing_to_ask_needs_no_client():
    questions = [q("first_name", "First name")]
    out, msg = ai.complete(None, questions, resolve(questions, FIELDS, PROFILE), FIELDS, PROFILE, JOB)
    assert msg == "" and out[0]["known"]


def test_why_us_answers_may_draw_on_the_posting():
    """A "why this company?" question is answered from the posting, not left empty for lack of a fact about it."""
    long = [q("q1", "What appeals to you about joining Acme?", kind="long_text")]
    client = FakeClient([{"matches": [{"qid": "q1", "field": "none"}]},
                         {"answers": [{"qid": "q1", "value": "Acme's payments work fits my API background."}]}])
    out, _ = ai.complete(client, long, resolve(long, FIELDS, PROFILE), FIELDS, PROFILE, JOB)
    system = client.calls[1]["system"]
    system = system if isinstance(system, str) else " ".join(b.get("text", "") for b in system)
    assert "JOB POSTING" in system and out[0]["source"] == "ai_drafted"
