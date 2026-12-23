"""Test utility: a fake client answering through `complete_json`, as every real client does (no network)."""
import json

from tools.llm import LLMMalformed, LLMRefused, LLMTruncated

USAGE = {"input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}


class Raw(str):
    """A reply given as the model's raw text (not JSON-encoded): text that isn't JSON fails as a malformed reply."""


class FakeClient:
    def __init__(self, replies):
        """replies: dicts (returned), Exceptions (raised), callables(call) -> dict, Raw text, or (reply, "max_tokens")
        / (reply, "refusal") for a reply cut short or declined."""
        self.replies = list(replies)
        self.calls = []

    def complete_json(self, *, system: str, user: str, schema: dict, max_tokens: int,
                      images=()) -> tuple[dict, dict]:
        call = {"system": system, "user": user, "schema": schema, "max_tokens": max_tokens,
                **({"images": list(images)} if images else {})}
        self.calls.append(call)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        stop = ""
        if isinstance(reply, tuple):
            reply, stop = reply
        if stop == "max_tokens":
            raise LLMTruncated("reply hit max_tokens")
        if stop == "refusal":
            raise LLMRefused("declined")
        if callable(reply):
            reply = reply(call)
        if isinstance(reply, Raw):
            try:
                reply = json.loads(reply)
            except ValueError as e:
                raise LLMMalformed(f"reply was not valid JSON: {e}") from e
        return reply, dict(USAGE)
