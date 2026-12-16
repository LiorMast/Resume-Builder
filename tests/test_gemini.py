import base64
import io
import json
import urllib.error

import pytest

from tools.llm import (GeminiClient, LLMRefused, LLMRequestError, LLMStop, LLMTruncated, LLMUnavailable, call_json,
                       make_client)


class Opener:
    """Fake urllib opener: replays (status, body) pairs; records requests."""

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        status, body = self.replies.pop(0)
        raw = json.dumps(body).encode()
        if status != 200:
            raise urllib.error.HTTPError(req.full_url, status, "err", {}, io.BytesIO(raw))
        return io.BytesIO(raw)


def ok_body(obj, finish="STOP"):
    return {"candidates": [{"finishReason": finish, "content": {"parts": [
        {"text": "thinking...", "thought": True}, {"text": json.dumps(obj)}]}}],
        "usageMetadata": {"promptTokenCount": 1000, "cachedContentTokenCount": 600, "candidatesTokenCount": 50,
                          "thoughtsTokenCount": 200}}


def client(replies):
    opener = Opener(replies)
    return GeminiClient(api_key="k", model="gemini-test", opener=opener, sleep=lambda s: None), opener


def test_gemini_parses_text_and_usage():
    c, opener = client([(200, ok_body({"ok": True}))])
    data, usage = call_json(c, system="SYS", user="USR", schema={"type": "object"})
    assert data == {"ok": True}
    assert usage == {"input_tokens": 400, "output_tokens": 250, "cache_read_input_tokens": 600,
                     "cache_creation_input_tokens": 0, "model": "gemini-test"}
    req = opener.requests[0]
    assert req.full_url.endswith("/models/gemini-test:generateContent")
    assert req.get_header("X-goog-api-key") == "k"
    body = json.loads(req.data)
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert body["contents"][0]["parts"][0]["text"] == "USR"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseJsonSchema"] == {"type": "object"}


def test_gemini_max_tokens_raises_truncated():
    c, _ = client([(200, ok_body({"ok": True}, finish="MAX_TOKENS"))])
    with pytest.raises(LLMTruncated):
        call_json(c, system="S", user="U", schema={})


def test_gemini_blocks_raise_refused():
    c, _ = client([(200, {"promptFeedback": {"blockReason": "SAFETY"}})])
    with pytest.raises(LLMRefused):
        call_json(c, system="S", user="U", schema={})
    c, _ = client([(200, ok_body({}, finish="SAFETY"))])
    with pytest.raises(LLMRefused):
        call_json(c, system="S", user="U", schema={})


def test_gemini_retries_transient_errors_then_succeeds():
    c, opener = client([(429, {"error": {"status": "RESOURCE_EXHAUSTED"}}), (503, {}), (200, ok_body({"ok": 1}))])
    data, _ = call_json(c, system="S", user="U", schema={})
    assert data == {"ok": 1} and len(opener.requests) == 3


def test_gemini_persistent_rate_limit_stops_the_run():
    c, _ = client([(429, {})] * 10)
    with pytest.raises(LLMStop):
        call_json(c, system="S", user="U", schema={})


def test_gemini_auth_and_missing_model_stop_the_run():
    for status in (401, 403, 404):
        c, _ = client([(status, {"error": {"message": "nope"}})])
        with pytest.raises(LLMStop):
            call_json(c, system="S", user="U", schema={})


def test_gemini_bad_request_fails_only_the_batch():
    c, _ = client([(400, {"error": {"message": "bad schema"}})])
    with pytest.raises(LLMRequestError):
        call_json(c, system="S", user="U", schema={})


def test_make_client_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert isinstance(make_client("gemini"), GeminiClient)
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(LLMUnavailable):
        make_client("gemini")


def test_cache_key_depends_on_model(tmp_path):
    from tests.fake_llm import FakeClient
    from tests.profile_fixture import mini_profile
    from tests.test_llm import KWS, _ok, _row
    from tools.llm import JsonlCache, classify_parts
    cache = JsonlCache(tmp_path / "c.jsonl")
    r = _row("EXB-dell-1", "Documented known issues")
    a = FakeClient([_ok()]); a.model = "model-a"
    classify_parts([r], mini_profile(), KWS, a, cache, concurrency=1)
    b = FakeClient([_ok()]); b.model = "model-b"
    classify_parts([r], mini_profile(), KWS, b, cache, concurrency=1)
    assert len(b.calls) == 1  # a different model does not reuse model-a's verdict


def test_gemini_paces_requests_by_min_interval():
    slept, now = [], [100.0]
    opener = Opener([(200, ok_body({"ok": 1}))] * 2)
    c = GeminiClient(api_key="k", model="m", opener=opener, sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)),
                     min_interval=12.0, clock=lambda: now[0])
    call_json(c, system="S", user="U", schema={})
    now[0] += 2.0
    call_json(c, system="S", user="U", schema={})
    assert slept == [10.0]


def test_gemini_rotates_to_next_model_when_daily_quota_is_exhausted():
    opener = Opener([(429, {"error": {"message": "Quota exceeded ... GenerateRequestsPerDayPerProjectPerModel-FreeTier"}}),
                     (200, ok_body({"ok": 1}))])
    c = GeminiClient(api_key="k", models=["model-a", "model-b"], opener=opener, sleep=lambda s: None)
    data, usage = call_json(c, system="S", user="U", schema={})
    assert data == {"ok": 1} and usage["model"] == "model-b" and c.model == "model-b"
    assert [r.full_url.rsplit("/", 1)[1] for r in opener.requests] == ["model-a:generateContent", "model-b:generateContent"]


def test_gemini_stops_when_every_model_is_exhausted():
    day = (429, {"error": {"message": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}})
    c = GeminiClient(api_key="k", models=["a", "b"], opener=Opener([day, day]), sleep=lambda s: None)
    with pytest.raises(LLMStop):
        call_json(c, system="S", user="U", schema={})


def test_classify_reuses_other_models_and_caches_under_model_used(tmp_path):
    from tests.fake_llm import FakeClient
    from tests.profile_fixture import mini_profile
    from tests.test_llm import KWS, _ok, _row
    from tools.llm import JsonlCache, classify_parts
    cache = JsonlCache(tmp_path / "c.jsonl")
    r1, r2 = _row("EXB-dell-1", "Documented known issues"), _row("EXB-dell-2", "Wrote guides")
    a = FakeClient([_ok()]); a.model = "model-a"
    classify_parts([r1], mini_profile(), KWS, a, cache, concurrency=1)
    b = FakeClient([_ok()]); b.model = "model-b"
    v, _ = classify_parts([r1, r2], mini_profile(), KWS, b, cache, concurrency=1, accept_models=["model-a"])
    assert set(v) == {"EXB-dell-1", "EXB-dell-2"} and len(b.calls) == 1
    v, _ = classify_parts([r1, r2], mini_profile(), KWS, None, cache, model="model-a", accept_models=["model-b"])
    assert set(v) == {"EXB-dell-1", "EXB-dell-2"}


def test_gemini_rotates_when_a_model_stays_overloaded():
    busy = (503, {"error": {"status": "UNAVAILABLE", "message": "high demand"}})
    opener = Opener([busy] * 7 + [(200, ok_body({"ok": 1}))])
    c = GeminiClient(api_key="k", models=["a", "b"], opener=opener, sleep=lambda s: None)
    data, usage = call_json(c, system="S", user="U", schema={})
    assert data == {"ok": 1} and usage["model"] == "b"


def test_gemini_skips_a_retired_model_and_tries_the_next():
    gone = (404, {"error": {"message": "This model models/a is no longer available to new users.", "status": "NOT_FOUND"}})
    opener = Opener([gone, (200, ok_body({"ok": 1}))])
    c = GeminiClient(api_key="k", models=["model-a", "model-b"], opener=opener, sleep=lambda s: None)
    data, usage = call_json(c, system="S", user="U", schema={})
    assert data == {"ok": 1} and usage["model"] == "model-b"


def test_gemini_sends_pictures_after_the_text():
    c, opener = client([(200, ok_body({"ok": True}))])
    call_json(c, system="S", user="Which squares?", schema={"type": "object"}, images=[b"\x89PNG one"])
    parts = json.loads(opener.requests[0].data)["contents"][0]["parts"]
    assert parts == [{"text": "Which squares?"},
                     {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(b"\x89PNG one").decode()}}]


def test_a_model_that_keeps_timing_out_hands_over_to_the_next():
    calls = []

    def opener(req, timeout=None):
        calls.append(req.full_url)
        if "/slow:" in req.full_url:
            raise TimeoutError("The read operation timed out")
        return io.BytesIO(json.dumps(ok_body({"ok": True})).encode())

    c = GeminiClient(api_key="k", models=["slow", "quick"], opener=opener, sleep=lambda s: None, max_retries=0)
    data, usage = call_json(c, system="S", user="U", schema={"type": "object"})
    assert data == {"ok": True} and usage["model"] == "quick" and len(calls) == 2
    call_json(c, system="S", user="U", schema={"type": "object"})
    assert len(calls) == 3  # the slow model is passed over from then on


def test_the_last_model_timing_out_fails_only_that_request():
    def opener(req, timeout=None):
        raise TimeoutError("The read operation timed out")

    c = GeminiClient(api_key="k", models=["slow"], opener=opener, sleep=lambda s: None, max_retries=1)
    with pytest.raises(LLMRequestError):
        call_json(c, system="S", user="U", schema={"type": "object"})
