"""Test utility: a fake Bedrock client that replays scripted JSON replies (no network)."""
import json
from types import SimpleNamespace


class Raw(str):
    """A reply returned verbatim as the text block (not JSON-encoded)."""


class FakeClient:
    def __init__(self, replies):
        """replies: list of dicts (returned as JSON), Exceptions (raised), or callables(kwargs) -> dict."""
        self.replies = list(replies)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        stop = "end_turn"
        if isinstance(reply, tuple):
            reply, stop = reply
        if callable(reply):
            reply = reply(kwargs)
        return SimpleNamespace(
            stop_reason=stop,
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=str(reply) if isinstance(reply, Raw) else json.dumps(reply))],
            usage=SimpleNamespace(input_tokens=100, output_tokens=50, cache_read_input_tokens=0,
                                  cache_creation_input_tokens=0))
