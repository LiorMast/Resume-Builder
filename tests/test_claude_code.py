"""The Claude Code client: Claude through `claude -p`, signed in as you are there."""
import base64
import json
import subprocess

import pytest

from tools.llm import ClaudeCodeClient, LLMRequestError, call_json

SCHEMA = {"type": "object", "properties": {"points": {"type": "array"}}}


class Run:
    """A stand-in for subprocess.run: prints the given events (one JSON object a line), or raises; records the call."""

    def __init__(self, *events, returncode=0, stderr="", raises=None):
        self.stdout = "".join(json.dumps(e) + "\n" for e in events)
        self.returncode, self.stderr, self.raises, self.calls = returncode, stderr, raises, []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if self.raises:
            raise self.raises
        return subprocess.CompletedProcess(cmd, self.returncode, self.stdout, self.stderr)


def result(**fields):
    return {"type": "result", "subtype": "success", "is_error": False,
            "usage": {"input_tokens": 2, "output_tokens": 110, "cache_creation_input_tokens": 1137}, **fields}


def ask(run, images=(b"PNG1",)):
    return call_json(ClaudeCodeClient(run=run, timeout=30), system="Solve it.", user="Where?", schema=SCHEMA,
                     images=images)


def test_claude_gets_the_text_and_pictures_and_answers_in_the_schema():
    run = Run({"type": "system", "subtype": "init"}, result(structured_output={"points": [{"x": 1, "y": 2}]}))
    reply, usage = ask(run)
    assert reply == {"points": [{"x": 1, "y": 2}]}
    assert usage["output_tokens"] == 110
    cmd, kwargs = run.calls[0]
    assert cmd[:2] == ["claude", "-p"] and kwargs["timeout"] == 30
    assert cmd[cmd.index("--json-schema") + 1] == json.dumps(SCHEMA)
    assert cmd[cmd.index("--system-prompt") + 1] == "Solve it."
    # it only answers: no tools, MCP servers, settings files (their hooks), commands or saved session
    assert cmd[cmd.index("--tools") + 1] == "" and cmd[cmd.index("--setting-sources") + 1] == ""
    assert {"--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"} <= set(cmd)
    message = json.loads(kwargs["input"])
    assert message["message"]["content"] == [
        {"type": "text", "text": "Where?"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                     "data": base64.b64encode(b"PNG1").decode()}}]


@pytest.mark.parametrize("run, says", [
    (Run(result(is_error=True, subtype="error_during_execution", result="Not logged in")), "Not logged in"),
    (Run(result(result="no structured reply")), "no structured reply"),
    (Run(returncode=1, stderr="Error: unknown option"), "unknown option"),
    (Run(raises=subprocess.TimeoutExpired("claude", 30)), "no reply in 30 s"),
])
def test_a_request_claude_cannot_answer_fails(run, says):
    with pytest.raises(LLMRequestError, match=says):
        ask(run)
