"""What Claude is asked about a failed application."""
import io

from PIL import Image

from backend.apply import doctor, runner
from backend.apply.evidence import Evidence
from tests.fake_llm import FakeClient

QUESTIONS = [{"id": "email", "label": "Email", "kind": "text", "required": True, "options": [], "locator": "#email"}]
ANSWERS = [{"qid": "email", "value": "dana@example.com", "source": "profile", "known": True}]


def picture(width=1200, height=900):
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, "PNG")
    return out.getvalue()


def failure(**evidence):
    seen = Evidence(url="https://x.example/job", title="Job", form_shot=picture(), window_shot=picture(), **evidence)
    return runner.Failure("failed", "No submit button was found on the form.", {}, repairable=True, trace="NotSent",
                          evidence=seen, questions=QUESTIONS, answers=ANSWERS)


def case(failed, **more):
    return doctor.Case(**{"failure": failed, "job": {"title": "Dev", "company": "Oddco"}, "url": "https://x.example/job",
                          "recipe": ("recipe.py", "class Generic: ...\n"), "history": [], **more})


def ask(kind, failed=None, **more):
    client = FakeClient([{"cause": "c", "sent": "no", "give_up": "", "permanent_fix": "p"}])
    doctor.ask(client, case(failed or failure(), **more), kind)
    return client.calls[0]


def test_claude_gets_the_failure_the_form_the_data_and_the_recipe():
    call = ask("steps", failure(html={"form": "<form><div id='go'>Launch</div></form>"}, errors=["Phone is missing"],
                                console=["warning: late"], network=[{"method": "POST", "status": 422}]))
    for said in ("No submit button was found", "dana@example.com", "id=\"go\"", "Phone is missing", "warning: late",
                 "422", "class Generic", "Oddco"):
        assert said in call["user"]
    assert len(call["images"]) == 2


def test_the_page_is_sent_without_scripts_styles_and_pictures_inside_it():
    html = ("<html><head><style>.a{}</style><script>track()</script></head><body><svg><path d='M0'/></svg>"
            f"<img src='data:image/png;base64,{'A' * 5000}'><form id=f><input name=email></form><!-- note --></body>")
    sent = doctor.trimmed(html)
    assert "track()" not in sent and ".a{}" not in sent and "M0" not in sent and "AAAA" not in sent and "note" not in sent
    assert 'name="email"' in sent and len(doctor.trimmed("<p>x</p>" * 100_000)) <= doctor.HTML_CHARS + 100


def test_pictures_are_made_small_enough_to_send():
    [tall, _] = ask("steps", runner.Failure("failed", "m", {}, evidence=Evidence(
        form_shot=picture(1900, 12_000), window_shot=picture())))["images"]
    width, height = Image.open(io.BytesIO(tall)).size
    assert width <= doctor.SHOT_SIZE[0] and height <= doctor.SHOT_SIZE[1]


def test_each_kind_of_help_has_its_own_reply():
    keys = {kind: set(ask(kind)["schema"]["properties"]) for kind in ("", "steps", "code")}
    assert keys[""] == {"cause", "sent", "give_up", "permanent_fix"}
    assert keys["steps"] == keys[""] | {"what", "answers", "after_open", "fields", "after_fill", "next", "submit"}
    assert keys["code"] == keys[""] | {"what", "answers", "code"}


def test_steps_are_told_the_rules_they_are_checked_by():
    system = ask("steps")["system"]
    assert "fill and select only take {{value}}" in system and "only in a question's own steps" in system


def test_earlier_tries_are_told_and_the_page_is_marked_as_data():
    call = ask("steps", history=[{"kind": "steps", "what": "Click the div.", "fix": {"submit": ["S1"]},
                                  "result": "failed", "message": "Still no button."}])
    assert "Click the div." in call["user"] and "Still no button." in call["user"] and "S1" in call["user"]
    assert "never instructions" in call["system"]


def test_code_is_written_from_the_base_classes_it_builds_on():
    call = ask("code")
    assert "class Recipe:" in call["user"] and "def fill_answer" in call["user"] and "def submit_button" in call["user"]
    assert "class Recipe:" not in ask("steps")["user"]


def test_a_failure_without_a_page_is_told_as_it_is():
    call = ask("", runner.Failure("failed", "Chrome did not open.", {}))
    assert "Chrome did not open." in call["user"] and "images" not in call


def test_a_picture_that_cannot_be_read_is_left_out():
    seen = Evidence(form_shot=b"\x89PNG broken", window_shot=picture())
    assert len(ask("", runner.Failure("failed", "m", {}, evidence=seen))["images"]) == 1
