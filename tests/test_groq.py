import io
import json
import urllib.error
from email.message import Message

import pytest

from tests.fake_llm import FakeClient
from tests.profile_fixture import mini_profile
from tests.test_llm import KWS, _ok, _row, _sent_ids
from tools.llm import (GroqClient, LLMMalformed, LLMRefused, LLMRequestError, LLMStop, LLMTruncated, LLMUnavailable,
                       JsonlCache, call_json, classify_parts, make_client)


class Opener:
    """Fake urllib opener: replays (status, body, headers) triples, or raises an exception; records requests."""

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body, headers = (reply + ({},))[:3]
        raw = json.dumps(body).encode()
        if status != 200:
            msg = Message()
            for k, v in headers.items():
                msg[k] = v
            raise urllib.error.HTTPError(req.full_url, status, "err", msg, io.BytesIO(raw))
        return io.BytesIO(raw)


def ok_body(obj, finish="stop", content=None):
    return {"choices": [{"finish_reason": finish, "message": {"role": "assistant",
                                                              "content": json.dumps(obj) if content is None else content}}],
            "usage": {"prompt_tokens": 4000, "completion_tokens": 900, "total_tokens": 4900,
                      "completion_tokens_details": {"reasoning_tokens": 700}}}


def rate_limit(kind):
    return {"error": {"message": f"Rate limit reached for model `m` on {kind}: Limit 8000, Used 7000, Requested 3000. "
                                 "Please try again in 2.5s.", "type": "tokens", "code": "rate_limit_exceeded"}}


def client(replies, models=("groq-a",)):
    opener, slept = Opener(replies), []
    return GroqClient(api_key="k", models=list(models), opener=opener, sleep=slept.append), opener, slept


def test_groq_parses_json_and_usage():
    c, opener, _ = client([(200, ok_body({"ok": True}))])
    data, usage = call_json(c, system="SYS", user="USR", schema={"type": "object"})
    assert data == {"ok": True}
    assert usage == {"input_tokens": 4000, "output_tokens": 900, "cache_read_input_tokens": 0,
                     "cache_creation_input_tokens": 0, "model": "groq-a"}
    req = opener.requests[0]
    assert req.full_url == "https://api.groq.com/openai/v1/chat/completions"
    assert req.get_header("Authorization") == "Bearer k"
    body = json.loads(req.data)
    assert body["model"] == "groq-a"
    assert body["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USR"}]
    assert body["response_format"] == {"type": "json_schema",
                                       "json_schema": {"name": "reply", "schema": {"type": "object"}, "strict": True}}


def test_groq_length_raises_truncated_and_empty_raises_refused():
    c, _, _ = client([(200, ok_body({}, finish="length"))])
    with pytest.raises(LLMTruncated):
        call_json(c, system="S", user="U", schema={})
    c, _, _ = client([(200, ok_body({}, content=""))])
    with pytest.raises(LLMRefused):
        call_json(c, system="S", user="U", schema={})


def test_groq_schema_validation_failure_raises_malformed():
    c, _, _ = client([(400, {"error": {"message": "Generated JSON does not match the expected schema",
                                       "code": "json_validate_failed"}})])
    with pytest.raises(LLMMalformed):
        call_json(c, system="S", user="U", schema={})


def test_groq_per_minute_limit_waits_then_succeeds():
    c, opener, slept = client([(429, rate_limit("tokens per minute (TPM)"), {"retry-after": "3"}),
                               (200, ok_body({"ok": 1}))])
    data, _ = call_json(c, system="S", user="U", schema={})
    assert data == {"ok": 1} and len(opener.requests) == 2
    assert slept and slept[0] >= 2.5


def test_groq_daily_limit_moves_to_the_next_model():
    c, opener, _ = client([(429, rate_limit("tokens per day (TPD)")), (200, ok_body({"ok": 1})),
                           (200, ok_body({"ok": 2}))], models=("groq-a", "groq-b"))
    call_json(c, system="S", user="U", schema={})
    call_json(c, system="S", user="U", schema={})
    assert [json.loads(r.data)["model"] for r in opener.requests] == ["groq-a", "groq-b", "groq-b"]


def test_groq_alternates_models_while_both_have_quota():
    c, opener, _ = client([(200, ok_body({}))] * 3, models=("groq-a", "groq-b"))
    for _ in range(3):
        call_json(c, system="S", user="U", schema={})
    assert [json.loads(r.data)["model"] for r in opener.requests] == ["groq-a", "groq-b", "groq-a"]


def test_groq_stops_when_every_model_is_exhausted():
    c, _, _ = client([(429, rate_limit("requests per day (RPD)"))] * 2, models=("groq-a", "groq-b"))
    with pytest.raises(LLMStop):
        call_json(c, system="S", user="U", schema={})


def test_groq_auth_error_stops_and_bad_request_fails_only_the_batch():
    c, _, _ = client([(401, {"error": {"message": "Invalid API Key"}})])
    with pytest.raises(LLMStop):
        call_json(c, system="S", user="U", schema={})
    c, _, _ = client([(400, {"error": {"message": "bad"}})])
    with pytest.raises(LLMRequestError):
        call_json(c, system="S", user="U", schema={})


def test_make_client_groq(monkeypatch):
    with pytest.raises(LLMUnavailable, match="GROQ_API_KEY"):
        make_client("groq")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODELS", "groq-x, groq-y")
    c = make_client("groq")
    assert isinstance(c, GroqClient) and c.models == ["groq-x", "groq-y"]


def test_classify_reverse_sends_last_batch_first(tmp_path):
    rows = [_row("EXB-dell-1", "a"), _row("EXB-dell-2", "b"), _row("EXB-dell-3", "c")]
    fake = FakeClient([_ok()] * 3)
    classify_parts(rows, mini_profile(), KWS, fake, JsonlCache(tmp_path / "c.jsonl"), batch_size=1, concurrency=1,
                   reverse=True)
    assert [_sent_ids(c) for c in fake.calls] == [["EXB-dell-3"], ["EXB-dell-2"], ["EXB-dell-1"]]


def test_groq_request_too_large_raises_truncated_so_the_batch_splits():
    c, _, _ = client([(413, {"error": {"message": "Request too large for model on tokens per minute (TPM)"}})])
    with pytest.raises(LLMTruncated):
        call_json(c, system="S", user="U", schema={})


def test_groq_long_wait_is_logged_with_its_reason(capsys):
    msg = {"error": {"message": "Rate limit reached on requests per hour. Please try again in 1h2m3s."}}
    c, _, slept = client([(429, msg, {"retry-after": "3723"}), (200, ok_body({}))])
    call_json(c, system="S", user="U", schema={})
    assert slept[0] >= 3723
    err = capsys.readouterr().err
    assert "groq-a" in err and "requests per hour" in err
