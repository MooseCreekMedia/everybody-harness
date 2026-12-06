"""Offline unit tests for the pure helpers in serve.py.

These cover the two pieces of the harness that can be verified without a
model, a container, or an evaluator: the tool-definition builder and the
middle-truncation applied to long tool results. Run with:

    MODEL_NAME=smoke-test OPENAI_API_KEY=smoke-test python -m pytest tests/ -q

(The environment variables exist because serve.py reads MODEL_NAME and
builds its API client at import time; the evaluator supplies real values.)
"""

import serve


def test_tool_builds_openai_function_spec():
    spec = serve.tool("bash", "Run a command.", command="string")
    assert spec["type"] == "function"
    fn = spec["function"]
    assert fn["name"] == "bash"
    assert fn["description"] == "Run a command."
    params = fn["parameters"]
    assert params["type"] == "object"
    assert params["properties"] == {"command": {"type": "string"}}
    assert params["required"] == ["command"]


def test_shipped_tools_are_the_documented_three():
    names = [t["function"]["name"] for t in serve.TOOLS]
    assert names == ["bash", "read_file", "write_file"]


def test_clip_returns_short_text_unchanged():
    text = "x" * (serve.RESULT_CHARS - 1)
    assert serve.clip(text) == text
    assert serve.clip("hello") == "hello"
    assert serve.clip("") == ""


def test_clip_returns_boundary_length_unchanged():
    text = "y" * serve.RESULT_CHARS
    assert serve.clip(text) == text


def test_clip_middle_truncates_long_text():
    text = "a" * 30_000 + "b" * 30_000
    out = serve.clip(text)
    half = serve.RESULT_CHARS // 2
    # Head and tail survive intact.
    assert out.startswith("a" * half)
    assert out.endswith("b" * half)
    # The marker reports exactly how many characters were cut.
    cut = len(text) - serve.RESULT_CHARS
    assert f"{cut} characters cut" in out
    # Output is the kept characters plus one short marker line.
    assert len(out) < serve.RESULT_CHARS + 64
