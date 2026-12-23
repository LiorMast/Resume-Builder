"""The Claude Code client: Claude through `claude -p`, signed in as you are there."""
import json
import subprocess

import pytest

from tools.llm import ClaudeCodeClient, LLMRequestError, LLMStop, call_json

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


def ask(run):
    return call_json(ClaudeCodeClient(run=run, timeout=30), system="Solve it.", user="Where?", schema=SCHEMA)


def test_claude_gets_the_text_and_answers_in_the_schema():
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
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5" and cmd[cmd.index("--effort") + 1] == "medium"
    assert cmd[cmd.index("--fallback-model") + 1] == "claude-opus-4-8" and usage["model"] == "claude-opus-5-5"
    message = json.loads(kwargs["input"])
    assert message["message"]["content"] == [{"type": "text", "text": "Where?"}]


@pytest.mark.parametrize("run, says", [
    (Run(result(result="no structured reply")), "no structured reply"),
    (Run(returncode=1, stderr="Error: unknown option"), "unknown option"),
    (Run(raises=subprocess.TimeoutExpired("claude", 30)), "no reply in 30 s"),
])
def test_a_request_claude_cannot_answer_fails(run, says):
    with pytest.raises(LLMRequestError, match=says):
        ask(run)


@pytest.mark.parametrize("says", ["Not logged in · Please run /login", "Claude AI usage limit reached|1766000000"])
def test_signed_out_or_out_of_usage_stops_the_run(says):
    with pytest.raises(LLMStop):
        ask(Run(result(is_error=True, subtype="success", result=says)))


def test_pictures_go_along_with_the_text():
    run = Run(result(structured_output={"points": []}))
    ClaudeCodeClient(run=run).complete_json(system="Look.", user="What is wrong?", schema=SCHEMA, max_tokens=100,
                                            images=[b"\x89PNG one", b"\xff\xd8 two"])
    content = json.loads(run.calls[0][1]["input"])["message"]["content"]
    assert [c["type"] for c in content] == ["text", "image", "image"]
    assert content[1]["source"] == {"type": "base64", "media_type": "image/png", "data": "iVBORyBvbmU="}
    assert content[2]["source"]["media_type"] == "image/jpeg"
