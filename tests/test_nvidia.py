import json

import pytest

from tests.test_groq import Opener, ok_body
from tools.llm import (LLMRequestError, LLMStop, LLMUnavailable, NvidiaClient, call_json, make_client, prices_for, spend_usd)


def client(replies, models=("nv-a",), **kw):
    opener, slept = Opener(replies), []
    return NvidiaClient(api_key="k", models=list(models), opener=opener, sleep=slept.append, **kw), opener, slept


def test_nvidia_request_follows_the_model_card():
    c, opener, _ = client([(200, ok_body({"ok": True}))])
    data, usage = call_json(c, system="SYS", user="USR", schema={"type": "object"})
    assert data == {"ok": True} and usage["model"] == "nv-a" and usage["output_tokens"] == 900
    req = opener.requests[0]
    assert req.full_url == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert req.get_header("Authorization") == "Bearer k"
    body = json.loads(req.data)
    assert body["model"] == "nv-a" and body["stream"] is False
    assert (body["temperature"], body["top_p"], body["seed"]) == (1, 0.95, 42)
    assert body["chat_template_kwargs"] == {"enable_thinking": True}
    assert body["max_tokens"] == 16384 and "max_completion_tokens" not in body
    assert body["response_format"]["json_schema"]["schema"] == {"type": "object"}
    system = body["messages"][0]
    assert system["role"] == "system" and system["content"].startswith("SYS") and '{"type": "object"}' in system["content"]
    assert body["messages"][1] == {"role": "user", "content": "USR"}


def test_nvidia_thinking_off_and_no_seed():
    c, opener, _ = client([(200, ok_body({}))], thinking=False, seed=None)
    call_json(c, system="S", user="U", schema={})
    body = json.loads(opener.requests[0].data)
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and "seed" not in body


@pytest.mark.parametrize("content", ['<think>9.8 > 9.11</think>\n{"ok": 1}', '```json\n{"ok": 1}\n```',
                                     '<think>x</think>```\n{"ok": 1}\n```'])
def test_nvidia_drops_reasoning_and_code_fences(content):
    c, _, _ = client([(200, ok_body({}, content=content))])
    assert call_json(c, system="S", user="U", schema={})[0] == {"ok": 1}


def test_nvidia_ignores_reasoning_content_field():
    body = ok_body({"ok": 1})
    body["choices"][0]["message"]["reasoning_content"] = "long chain of thought"
    c, _, _ = client([(200, body)])
    assert call_json(c, system="S", user="U", schema={})[0] == {"ok": 1}


def test_nvidia_rate_limit_waits_and_auth_error_stops(capsys):
    c, opener, slept = client([(429, {"status": 429, "title": "Too Many Requests"}, {"retry-after": "2"}),
                               (200, ok_body({"ok": 1}))])
    assert call_json(c, system="S", user="U", schema={})[0] == {"ok": 1}
    assert len(opener.requests) == 2 and slept[0] >= 2
    c, _, _ = client([(401, {"status": 401, "title": "Unauthorized", "detail": "Authentication failed"})])
    with pytest.raises(LLMStop, match="NVIDIA HTTP 401"):
        call_json(c, system="S", user="U", schema={})


def test_nvidia_long_wait_logs_the_detail_message(capsys):
    c, _, slept = client([(429, {"status": 429, "detail": "Rate limit exceeded"}, {"retry-after": "90"}),
                          (200, ok_body({}))])
    call_json(c, system="S", user="U", schema={})
    err = capsys.readouterr().err
    assert "NVIDIA nv-a" in err and "Rate limit exceeded" in err


def test_make_client_nvidia(monkeypatch):
    with pytest.raises(LLMUnavailable, match="NVIDIA_API_KEY"):
        make_client("nvidia")
    monkeypatch.setenv("NVIDIA_API_KEY", "k")
    c = make_client("nvidia")
    assert isinstance(c, NvidiaClient) and len(c.models) > 1 and c.thinking  # never one alone: free endpoints go down
    monkeypatch.setenv("NVIDIA_MODELS", "nv-x, nv-y")
    monkeypatch.setenv("NVIDIA_THINKING", "0")
    c = make_client("nvidia")
    assert c.models == ["nv-x", "nv-y"] and not c.thinking


def test_nvidia_models_are_priced_as_free():
    assert prices_for("nvidia/nemotron-3.5-bolt-e4b")["input"] == 0
    assert spend_usd({"input_tokens": 10**6, "output_tokens": 10**6}, "nvidia/nemotron-3.5-bolt-e4b") == 0


def test_text_only_requests_are_unchanged():
    c, opener, _ = client([(200, ok_body({"ok": True}))])
    call_json(c, system="S", user="U", schema={"type": "object"})
    assert json.loads(opener.requests[0].data)["messages"][1]["content"] == "U"


def test_make_client_takes_a_shorter_timeout_and_fewer_retries(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "k")
    patient = make_client("nvidia")
    assert (patient.timeout, patient.max_retries) == (300, 5)
    quick = make_client("nvidia", timeout=90, max_retries=1)
    assert (quick.timeout, quick.max_retries) == (90, 1)


def test_a_silent_endpoint_gives_up_after_its_retries():
    class Silent:
        calls = 0

        def __call__(self, req, timeout=None):
            Silent.calls += 1
            raise TimeoutError("timed out")

    c = NvidiaClient(api_key="k", models=["nv-a"], opener=Silent(), sleep=lambda s: None, max_retries=1)
    with pytest.raises(LLMRequestError, match="no reply in"):
        call_json(c, system="S", user="U", schema={})
    assert Silent.calls == 2


GONE = (404, {"status": 404, "title": "Not Found", "detail": "Function 'f': Not found for account 'a'"})
DEGRADED = (400, {"status": 400, "title": "Bad Request", "detail": "Function id 'f': DEGRADED function cannot be invoked"})


def asked(opener):
    return [json.loads(r.data)["model"] for r in opener.requests]


@pytest.mark.parametrize("failure", [TimeoutError("timed out"), GONE, DEGRADED])
def test_a_model_that_is_down_gives_way_to_the_next_for_good(failure):
    c, opener, _ = client([failure, (200, ok_body({"ok": 1})), (200, ok_body({"ok": 2}))], models=("nv-down", "nv-b"))
    assert [call_json(c, system="S", user="U", schema={})[0] for _ in range(2)] == [{"ok": 1}, {"ok": 2}]
    assert asked(opener) == ["nv-down", "nv-b", "nv-b"]


def test_the_last_model_is_asked_again_and_named_when_it_stays_silent():
    c, opener, _ = client([TimeoutError("timed out")] * 3, models=("nv-a", "nv-b"), max_retries=1, timeout=45)
    with pytest.raises(LLMRequestError, match="nv-b: no reply in 45 s"):
        call_json(c, system="S", user="U", schema={})
    assert asked(opener) == ["nv-a", "nv-b", "nv-b"]


@pytest.mark.parametrize("failure, said", [(GONE, "HTTP 404"), (DEGRADED, "DEGRADED")])
def test_with_no_model_left_the_reason_is_told(failure, said):
    c, _, _ = client([failure])
    with pytest.raises(LLMStop, match=f"nv-a.*{said}"):
        call_json(c, system="S", user="U", schema={})
