"""Offline unit tests for the pure helpers in serve.py.

These cover the pieces of the harness that can be verified without a
model, a container, or an evaluator: the tool-definition builder, the
middle-truncation applied to long tool results, the Claude cache-marking
in `marked()`, and the context trimming in `shorten()` (with a stub
session). Run with:

    MODEL_NAME=smoke-test OPENAI_API_KEY=smoke-test python -m pytest tests/ -q

(The environment variables exist because serve.py reads MODEL_NAME and
builds its API client at import time; the evaluator supplies real values.)
"""

import asyncio
import json

import httpx2
import openai
import pytest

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



# --- marked(): Claude cache-marking -------------------------------------


def _messages():
    return [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "middle message"},
        {"role": "user", "content": "newest message"},
    ]


def test_marked_returns_messages_itself_for_other_models(monkeypatch):
    monkeypatch.setattr(serve, "CACHE_MARK", False)
    messages = _messages()
    assert serve.marked(messages) is messages


def test_marked_marks_system_and_newest_for_claude(monkeypatch):
    monkeypatch.setattr(serve, "CACHE_MARK", True)
    messages = _messages()
    out = serve.marked(messages)
    assert out is not messages
    for index, text in ((0, "system prompt"), (2, "newest message")):
        assert out[index]["content"] == [
            {
                "type": "text",
                "text": text,
                "cache_control": {"type": "ephemeral"},
            }
        ]
        # Other fields of the message are preserved.
        assert out[index]["role"] == messages[index]["role"]
    # The middle message is left alone (the same object).
    assert out[1] is messages[1]
    # The stored conversation is not mutated: each turn marks its own copy.
    assert messages == _messages()


def test_marked_single_message_is_marked_once(monkeypatch):
    monkeypatch.setattr(serve, "CACHE_MARK", True)
    out = serve.marked([{"role": "system", "content": "only message"}])
    assert len(out) == 1
    assert out[0]["content"] == [
        {
            "type": "text",
            "text": "only message",
            "cache_control": {"type": "ephemeral"},
        }
    ]


def test_marked_empty_list_returns_empty_for_claude(monkeypatch):
    # An empty conversation used to raise IndexError ({0, len(out) - 1}
    # indexes out[0]); there is nothing to mark, so it comes back empty.
    monkeypatch.setattr(serve, "CACHE_MARK", True)
    assert serve.marked([]) == []


def test_marked_non_string_content_gets_top_level_mark(monkeypatch):
    monkeypatch.setattr(serve, "CACHE_MARK", True)
    messages = [
        {"role": "system", "content": ""},
        {"role": "assistant"},
    ]
    out = serve.marked(messages)
    # Empty / missing content cannot be wrapped as a text block, so the
    # mark goes on the message itself and the content is untouched.
    assert out[0]["cache_control"] == {"type": "ephemeral"}
    assert out[0]["content"] == ""
    assert out[1]["cache_control"] == {"type": "ephemeral"}
    assert "content" not in out[1]
    assert "cache_control" not in messages[0]
    assert "cache_control" not in messages[1]


# --- shorten(): context trimming -----------------------------------------

CUT_SUFFIX = "\n[... cut to save context; run the tool again if needed]"


class StubSession:
    """The smallest session shorten() needs: an async log()."""

    def __init__(self):
        self.logs = []

    async def log(self, text):
        self.logs.append(text)


def _tool(content):
    return {"role": "tool", "tool_call_id": "1", "content": content}


def _run_shorten(messages):
    session = StubSession()
    result = asyncio.run(serve.shorten(session, messages))
    return result, session


def test_shorten_returns_false_when_nothing_is_long():
    messages = [
        _tool("short"),
        # Exactly at the threshold is not long: the check is strictly over.
        _tool("x" * (2 * serve.CUT_KEEP)),
        # A long non-tool message is never a candidate.
        {"role": "user", "content": "y" * (3 * serve.CUT_KEEP)},
    ]
    result, session = _run_shorten(messages)
    assert result is False
    assert session.logs == []
    assert messages[0]["content"] == "short"
    assert len(messages[1]["content"]) == 2 * serve.CUT_KEEP


def test_shorten_cuts_one_long_tool_result_to_cut_keep():
    long_text = "a" * (2 * serve.CUT_KEEP + 500)
    messages = [_tool(long_text)]
    result, session = _run_shorten(messages)
    assert result is True
    assert messages[0]["content"] == long_text[: serve.CUT_KEEP] + CUT_SUFFIX
    # The kept prefix is exactly CUT_KEEP characters.
    kept = messages[0]["content"][: -len(CUT_SUFFIX)]
    assert len(kept) == serve.CUT_KEEP == 1000
    assert session.logs == ["context full: cut 1 old tool results"]


def test_shorten_cuts_only_the_older_half_of_long_tool_results():
    messages = [
        _tool("a" * 3000),
        {"role": "user", "content": "between"},
        _tool("b" * 3000),
        _tool("c" * 3000),
        _tool("d" * 3000),
    ]
    result, session = _run_shorten(messages)
    assert result is True
    # Four long tool results: the older half (the first two) are cut.
    assert messages[0]["content"] == "a" * serve.CUT_KEEP + CUT_SUFFIX
    assert messages[2]["content"] == "b" * serve.CUT_KEEP + CUT_SUFFIX
    # The newer half survive intact for a later call.
    assert messages[3]["content"] == "c" * 3000
    assert messages[4]["content"] == "d" * 3000
    assert session.logs == ["context full: cut 2 old tool results"]


def test_shorten_three_long_results_cuts_one_and_progresses():
    messages = [_tool("a" * 3000), _tool("b" * 3000), _tool("c" * 3000)]
    result, session = _run_shorten(messages)
    assert result is True
    # max(1, 3 // 2) == 1: only the oldest is cut on this call.
    assert messages[0]["content"].endswith(CUT_SUFFIX)
    assert messages[1]["content"] == "b" * 3000
    assert messages[2]["content"] == "c" * 3000
    assert session.logs == ["context full: cut 1 old tool results"]
    # A second call progresses to the next-oldest long result.
    result, session = _run_shorten(messages)
    assert result is True
    assert messages[1]["content"] == "b" * serve.CUT_KEEP + CUT_SUFFIX
    assert messages[2]["content"] == "c" * 3000


# --- trace_event(): the optional structured run trace --------------------


def _trace_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_trace_event_writes_nothing_when_disabled(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", None)
    serve.trace_event("run_start", model="m")
    assert not target.exists()


def test_trace_event_appends_jsonl_records(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    serve.trace_event("run_start", model="m", workdir="/app")
    serve.trace_event("tool_call", tool="bash", arguments="ls")
    records = _trace_lines(target)
    assert [r["event"] for r in records] == ["run_start", "tool_call"]
    assert records[0]["model"] == "m"
    assert records[0]["workdir"] == "/app"
    assert records[1]["tool"] == "bash"
    # Every record carries a numeric timestamp.
    assert all(isinstance(r["time"], float) for r in records)


def test_trace_event_unwritable_path_is_silently_ignored(monkeypatch, tmp_path):
    # A missing parent directory makes open() raise OSError; the run must
    # not break, exactly as if tracing were off.
    monkeypatch.setattr(serve, "TRACE_FILE", str(tmp_path / "nope" / "t.jsonl"))
    serve.trace_event("run_start", model="m")  # must not raise


def test_shorten_emits_context_trim_trace(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    messages = [_tool("a" * 3000), _tool("b" * 3000)]
    result, _session = _run_shorten(messages)
    assert result is True
    records = _trace_lines(target)
    assert records[0]["event"] == "context_trim"
    assert records[0]["cut"] == 1


class _ApiError(Exception):
    status_code = 429


class RetrySession(StubSession):
    def time_left(self):
        return None


def test_recover_emits_retry_trace(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    session = RetrySession()
    # A zero wait keeps the test instant; recover() sleeps for real.
    result = asyncio.run(
        serve.recover(session, [], _ApiError("slow down"), iter([0]), 240)
    )
    assert result is True
    records = _trace_lines(target)
    assert records[0]["event"] == "retry"
    assert records[0]["status"] == 429
    assert records[0]["wait_sec"] == 0


# --- solve(): a full run emits the full trace sequence --------------------


class _Usage:
    prompt_tokens = 10
    completion_tokens = 5
    prompt_tokens_details = None


class _Message:
    def __init__(self, content, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls

    def model_dump(self, exclude_none=True):
        out = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            out["tool_calls"] = self.tool_calls
        return out


class _Reply:
    def __init__(self, content, tool_calls=None, finish="stop"):
        self.usage = _Usage()
        message = _Message(content, tool_calls)
        self.choices = [
            type("C", (), {"message": message, "finish_reason": finish})()
        ]


class SolveSession(StubSession):
    workdir = "/app"
    instruction = "do the thing"

    def __init__(self):
        super().__init__()
        self.final_message = ""
        self.usage_calls = []

    def time_left(self):
        return None

    async def usage(self, model, input_tokens=0, output_tokens=0,
                    cache_read_tokens=0):
        self.usage_calls.append((model, input_tokens, output_tokens))

    async def exec(self, command, timeout_sec=120):
        return {"exit_code": 0, "output": "listed"}


def test_solve_emits_full_trace_sequence(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    tool_call = {
        "id": "1",
        "type": "function",
        "function": {"name": "bash", "arguments": '{"command": "ls"}'},
    }
    replies = [
        _Reply(None, tool_calls=[tool_call], finish="tool_calls"),
        _Reply("done summary"),
    ]

    async def create(**kwargs):
        return replies.pop(0)

    fake_client = type(
        "FakeClient",
        (),
        {"chat": type(
            "Chat", (),
            {"completions": type("Comp", (), {"create": staticmethod(create)})()},
        )()},
    )()
    monkeypatch.setattr(serve, "client", fake_client)
    session = SolveSession()
    result = asyncio.run(serve.solve(session))
    assert result == "done summary"
    events = [r["event"] for r in _trace_lines(target)]
    assert events == [
        "run_start", "usage", "tool_call", "tool_result", "usage", "final",
    ]
    records = _trace_lines(target)
    assert records[2]["tool"] == "bash"
    assert records[-1]["final_message"] == "done summary"


def test_solve_skips_usage_reporting_when_reply_has_none(monkeypatch, tmp_path):
    # serve.py:364->379 never ran under branch coverage: every
    # fake-client reply carries _Usage(), so a reply with usage=None
    # — a model call that reports no token counts — has no test
    # proving the run still completes with no usage frame and no
    # usage trace event.
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    reply = _Reply("done summary")
    reply.usage = None

    async def create(**kwargs):
        return reply

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()
    result = asyncio.run(serve.solve(session))
    assert result == "done summary"
    assert session.usage_calls == []
    assert [r["event"] for r in _trace_lines(target)] == [
        "run_start", "final",
    ]


# --- solve(): the wrap-up message when the deadline is near --------------
#
# serve.py:333-335 never ran under coverage: with under WRAP_UP_SEC left,
# solve() appends the WRAP_UP message once, emits a wrap_up trace event,
# and calls the model with tool_choice="none".


class WrapUpSession(SolveSession):
    def time_left(self):
        return 100  # under WRAP_UP_SEC (240)


def _fake_client(create):
    return type(
        "FakeClient",
        (),
        {"chat": type(
            "Chat", (),
            {"completions": type("Comp", (), {"create": staticmethod(create)})()},
        )()},
    )()


def test_solve_appends_wrap_up_once_when_time_is_short(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    seen = []

    async def create(**kwargs):
        seen.append(kwargs)
        return _Reply("done summary")

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = WrapUpSession()
    result = asyncio.run(serve.solve(session))
    assert result == "done summary"
    assert len(seen) == 1
    assert seen[0]["tool_choice"] == "none"
    messages = seen[0]["messages"]
    assert messages[-1] == dict(serve.WRAP_UP)
    assert messages.count(dict(serve.WRAP_UP)) == 1
    records = _trace_lines(target)
    wrap_ups = [r for r in records if r["event"] == "wrap_up"]
    assert len(wrap_ups) == 1
    assert wrap_ups[0]["seconds_left"] == 100
    assert [r["event"] for r in records] == [
        "run_start", "wrap_up", "usage", "final",
    ]


def test_solve_retries_after_model_call_timeout(monkeypatch, tmp_path):
    # serve.py:348-349 never ran under coverage: a model call that times
    # out is retried instead of failing the run.
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    calls = [0]

    async def create(**kwargs):
        calls[0] += 1
        if calls[0] == 1:
            raise asyncio.TimeoutError()
        return _Reply("done summary")

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()
    result = asyncio.run(serve.solve(session))
    assert result == "done summary"
    assert calls[0] == 2
    # The timed-out call is retried at once and the retry is recorded,
    # so the trace shows the run retried instead of looking clean.
    records = _trace_lines(target)
    assert [r["event"] for r in records] == [
        "run_start", "retry", "usage", "final",
    ]
    assert records[1]["reason"] == "timeout"


def _api_error(status=None):
    request = httpx2.Request(
        "POST", "https://example.invalid/v1/chat/completions"
    )
    if status is None:
        # A plain APIError carries no status_code: no HTTP answer came back.
        return openai.APIError("no HTTP answer", request=request, body=None)
    return openai.APIStatusError(
        "model call failed",
        response=httpx2.Response(status, request=request),
        body=None,
    )


def test_solve_retries_after_retryable_api_error(monkeypatch, tmp_path):
    # serve.py:350-353 never ran under coverage: an APIError with no HTTP
    # answer is retryable, so solve() waits (the first RETRY_WAITS value)
    # and calls the model again instead of failing the run.
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    sleeps = _record_sleep(monkeypatch)
    calls = [0]

    async def create(**kwargs):
        calls[0] += 1
        if calls[0] == 1:
            raise _api_error()
        return _Reply("done summary")

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()
    result = asyncio.run(serve.solve(session))
    assert result == "done summary"
    assert calls[0] == 2
    assert sleeps == [serve.RETRY_WAITS[0]]
    assert [r["event"] for r in _trace_lines(target)] == [
        "run_start", "retry", "usage", "final",
    ]


def test_solve_raises_after_non_retryable_api_error(monkeypatch, tmp_path):
    # The same path with a 401: recover() returns False and solve() lets
    # the error rise instead of retrying.
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))

    async def create(**kwargs):
        raise _api_error(401)

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()
    with pytest.raises(openai.APIError):
        asyncio.run(serve.solve(session))


# --- solve(): nudging an empty or cut-off reply ---------------------------
#
# serve.py:390-402 never ran under coverage: an empty reply and a reply
# cut off at the output limit both nudge the model to continue, up to
# MAX_NUDGES, carrying the partial text forward.


def _solve_with_replies(monkeypatch, tmp_path, replies):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    queue = list(replies)

    async def create(**kwargs):
        return queue.pop(0)

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()
    result = asyncio.run(serve.solve(session))
    return result, session, _trace_lines(target)


def test_solve_nudges_an_empty_reply(monkeypatch, tmp_path):
    result, _session, records = _solve_with_replies(
        monkeypatch, tmp_path, [_Reply(""), _Reply("done summary")]
    )
    assert result == "done summary"
    nudges = [r for r in records if r["event"] == "nudge"]
    assert len(nudges) == 1
    assert nudges[0]["count"] == 1
    assert nudges[0]["reason"] == "empty"
    assert [r["event"] for r in records] == [
        "run_start", "usage", "nudge", "usage", "final",
    ]


def test_solve_carries_partial_text_after_a_cut_off_reply(monkeypatch, tmp_path):
    result, _session, records = _solve_with_replies(
        monkeypatch, tmp_path,
        [_Reply("partial", finish="length"), _Reply("rest")],
    )
    assert result == "partialrest"
    nudges = [r for r in records if r["event"] == "nudge"]
    assert len(nudges) == 1
    assert nudges[0]["reason"] == "length"


def test_solve_stops_nudging_at_max_nudges(monkeypatch, tmp_path):
    # Three empty replies exhaust MAX_NUDGES; the fourth returns as the
    # final message instead of looping forever.
    result, session, records = _solve_with_replies(
        monkeypatch, tmp_path, [_Reply("")] * 4
    )
    assert result == ""
    assert session.final_message == ""
    assert len([r for r in records if r["event"] == "nudge"]) == 3


# --- solve(): the trace closes on cancellation -----------------------------
#
# A run cancelled at the deadline — the normal end of a timed-out task
# under an evaluator — used to leave its trace ending at the last
# tool_call / usage event with no closing record: reproduced Dec 26,
# 2026 with a fake client blocked in create(), the trace held only
# ['run_start']. solve() now emits a `cancelled` event carrying the
# latest summary and re-raises, so taskbridge's cancellation semantics
# are unchanged.


def test_solve_traces_cancelled_and_keeps_latest_summary(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    tool_call = {
        "id": "1",
        "type": "function",
        "function": {"name": "bash", "arguments": '{"command": "ls"}'},
    }
    entered = asyncio.Event()
    calls = {"n": 0}

    async def create(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return _Reply(
                "worked so far", tool_calls=[tool_call], finish="tool_calls"
            )
        entered.set()
        await asyncio.sleep(3600)  # never answers; cancellation lands here

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()

    async def main():
        task = asyncio.create_task(serve.solve(session))
        await asyncio.wait_for(entered.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())
    records = _trace_lines(target)
    assert [r["event"] for r in records] == [
        "run_start", "usage", "tool_call", "tool_result", "cancelled",
    ]
    assert records[-1]["final_message"] == "worked so far"
    assert records[-1]["chars"] == len("worked so far")


# --- solve(): the trace closes on a failed run ------------------------------
#
# The same class as the item above: a non-retryable model error used to
# leave the trace open (reproduced Dec 26, 2026 with a 403 APIError —
# recover() returns False, solve() re-raises, trace held only
# ['run_start']). solve() now emits an `error` event carrying the error
# and the latest summary before the exception propagates.


def test_solve_traces_error_and_keeps_latest_summary(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))

    async def create(**kwargs):
        err = openai.APIError("forbidden: bad key", request=None, body=None)
        err.status_code = 403  # non-retryable: recover() returns False
        raise err

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()
    session.final_message = "partial summary"
    with pytest.raises(openai.APIError):
        asyncio.run(serve.solve(session))
    records = _trace_lines(target)
    assert [r["event"] for r in records] == ["run_start", "error"]
    assert records[-1]["error"] == "forbidden: bad key"
    assert records[-1]["final_message"] == "partial summary"
    assert records[-1]["chars"] == len("partial summary")


# --- solve(): the trace closes on any other run-ending error --------------
#
# The same class as the item above: solve() only handled CancelledError
# and APIError, so any other exception escaping the loop left the trace
# open (reproduced Dec 28, 2026 with a fake client — a RuntimeError from
# the model call left the trace at ['run_start'], and a reply with an
# empty choices list raised IndexError and left it at ['run_start',
# 'usage']). solve() now emits an `error` event for any other exception
# too, carrying the error and the latest summary before re-raising.


def test_solve_traces_unexpected_error_and_keeps_latest_summary(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))

    async def create(**kwargs):
        raise RuntimeError("boom: transport died")

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()
    session.final_message = "partial summary"
    with pytest.raises(RuntimeError, match="boom: transport died"):
        asyncio.run(serve.solve(session))
    records = _trace_lines(target)
    assert [r["event"] for r in records] == ["run_start", "error"]
    assert records[-1]["error"] == "boom: transport died"
    assert records[-1]["final_message"] == "partial summary"
    assert records[-1]["chars"] == len("partial summary")


def test_solve_traces_malformed_reply_with_empty_choices(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))

    class _EmptyChoices:
        usage = _Usage()
        choices = []

    async def create(**kwargs):
        return _EmptyChoices()

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = SolveSession()
    session.final_message = "partial summary"
    with pytest.raises(IndexError):
        asyncio.run(serve.solve(session))
    records = _trace_lines(target)
    assert [r["event"] for r in records] == ["run_start", "usage", "error"]
    assert records[-1]["error"] == "list index out of range"
    assert records[-1]["final_message"] == "partial summary"
    assert records[-1]["chars"] == len("partial summary")


# --- solve(): the minutes-left annotation on tool results -----------------
#
# serve.py:421-424 never ran under coverage: after each tool result, the
# tool message gains a "[N minutes left]" line computed from time_left().


class TimedSession(SolveSession):
    def time_left(self):
        return 3600  # an hour left: not a wrap-up, so tools still run


def test_solve_annotates_tool_result_with_minutes_left(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    tool_call = {
        "id": "1",
        "type": "function",
        "function": {"name": "bash", "arguments": '{"command": "ls"}'},
    }
    seen = []
    queue = [
        _Reply(None, tool_calls=[tool_call], finish="tool_calls"),
        _Reply("done summary"),
    ]

    async def create(**kwargs):
        seen.append(kwargs)
        return queue.pop(0)

    monkeypatch.setattr(serve, "client", _fake_client(create))
    session = TimedSession()
    result = asyncio.run(serve.solve(session))
    assert result == "done summary"
    assert len(seen) == 2
    tool_message = seen[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    assert tool_message["content"] == "exit code 0\nlisted\n[60 minutes left]"


# --- solve(): malformed tool calls and a passed deadline ------------------
#
# A non-conforming endpoint can return a tool call with a field missing
# (model_dump(exclude_none=True) drops nulls). solve() used to index the
# call dict directly and die with KeyError before run_tool() — whose
# contract promises an error string for any tool failure — ever saw it.
# And a deadline passing during the tool calls used to annotate the
# result with negative minutes.


def _solve_with_tool_call(monkeypatch, tmp_path, tool_call, session):
    """Runs solve() against one tool-call reply, then a summary reply.

    Returns (result, trace records, messages the second call received).
    """
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    seen = []
    queue = [
        _Reply(None, tool_calls=[tool_call], finish="tool_calls"),
        _Reply("done summary"),
    ]

    async def create(**kwargs):
        seen.append(kwargs)
        return queue.pop(0)

    monkeypatch.setattr(serve, "client", _fake_client(create))
    result = asyncio.run(serve.solve(session))
    return result, _trace_lines(target), seen[1]["messages"]


def test_solve_survives_tool_call_missing_arguments(monkeypatch, tmp_path):
    tool_call = {"id": "1", "type": "function", "function": {"name": "bash"}}
    result, records, messages = _solve_with_tool_call(
        monkeypatch, tmp_path, tool_call, SolveSession()
    )
    assert result == "done summary"
    assert [r["event"] for r in records] == [
        "run_start", "usage", "tool_call", "tool_result", "usage", "final",
    ]
    tool_message = messages[-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == "1"
    assert tool_message["content"] == "error: KeyError: 'command'"


def test_solve_survives_tool_call_missing_id(monkeypatch, tmp_path):
    tool_call = {
        "type": "function",
        "function": {"name": "bash", "arguments": '{"command": "ls"}'},
    }
    result, records, messages = _solve_with_tool_call(
        monkeypatch, tmp_path, tool_call, SolveSession()
    )
    assert result == "done summary"
    tool_message = messages[-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == ""
    assert tool_message["content"] == "exit code 0\nlisted"


def test_solve_survives_tool_call_missing_function(monkeypatch, tmp_path):
    tool_call = {"id": "1", "type": "function"}
    result, records, messages = _solve_with_tool_call(
        monkeypatch, tmp_path, tool_call, SolveSession()
    )
    assert result == "done summary"
    tool_message = messages[-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == "1"
    assert tool_message["content"] == "error: there is no tool named None"


class DeadlinePassingSession(TimedSession):
    """300 s left at the loop check, past the deadline after the call."""

    def __init__(self):
        super().__init__()
        self.calls = 0

    def time_left(self):
        self.calls += 1
        return 300 if self.calls == 1 else -30


def test_solve_clamps_minutes_left_at_zero(monkeypatch, tmp_path):
    tool_call = {
        "id": "1",
        "type": "function",
        "function": {"name": "bash", "arguments": '{"command": "ls"}'},
    }
    result, records, messages = _solve_with_tool_call(
        monkeypatch, tmp_path, tool_call, DeadlinePassingSession()
    )
    assert result == "done summary"
    # The wrap-up message is appended after the tool message, so find
    # the tool message by role rather than by position.
    tool_message = [m for m in messages if m["role"] == "tool"][-1]
    assert tool_message["content"] == "exit code 0\nlisted\n[0 minutes left]"


# --- run_tool(): argument handling and error branches ---------------------


class ToolSession(StubSession):
    async def exec(self, command, timeout_sec=120):
        return {"exit_code": 0, "output": f"ran {command}"}

    async def read_file(self, path):
        return b"file body"

    async def write_file(self, path, data, append=False):
        return len(data)


def _fn(name, arguments):
    return {"name": name, "arguments": arguments}


def test_run_tool_bash_returns_exit_code_and_output():
    fn = _fn("bash", '{"command": "ls"}')
    out = asyncio.run(serve.run_tool(ToolSession(), fn))
    assert out == "exit code 0\nran ls"
    # Valid arguments are rewritten as canonical JSON.
    assert fn["arguments"] == '{"command": "ls"}'


def test_run_tool_invalid_json_arguments_are_rewritten():
    fn = _fn("bash", "not json")
    out = asyncio.run(serve.run_tool(ToolSession(), fn))
    assert out.startswith("error: the arguments are not a JSON object")
    assert fn["arguments"] == "{}"


def test_run_tool_non_object_arguments_are_rewritten():
    fn = _fn("bash", "[1, 2]")
    out = asyncio.run(serve.run_tool(ToolSession(), fn))
    assert out.startswith("error: the arguments are not a JSON object")
    assert fn["arguments"] == "{}"


def test_run_tool_unknown_tool_name():
    out = asyncio.run(serve.run_tool(ToolSession(), _fn("nope", "{}")))
    assert out == "error: there is no tool named nope"


def test_run_tool_read_and_write():
    out = asyncio.run(
        serve.run_tool(ToolSession(), _fn("read_file", '{"path": "a.txt"}'))
    )
    assert out == "file body"
    out = asyncio.run(
        serve.run_tool(
            ToolSession(),
            _fn("write_file", '{"path": "b.txt", "content": "hello"}'),
        )
    )
    assert out == "wrote 5 bytes to b.txt"


def test_run_tool_missing_arguments_field_returns_error_string():
    # Some endpoints omit "arguments" on an empty call; that used to
    # raise KeyError out of run_tool() and end the run.
    fn = {"name": "bash"}
    out = asyncio.run(serve.run_tool(ToolSession(), fn))
    assert out.startswith("error: ")
    assert fn["arguments"] == "{}"


def test_run_tool_missing_name_field_returns_error_string():
    fn = {"arguments": "{}"}
    out = asyncio.run(serve.run_tool(ToolSession(), fn))
    assert out == "error: there is no tool named None"


def test_run_tool_task_error_becomes_error_string():
    class FailingSession(ToolSession):
        async def exec(self, command, timeout_sec=120):
            raise serve.taskbridge.TaskError("container refused")

    out = asyncio.run(
        serve.run_tool(FailingSession(), _fn("bash", '{"command": "ls"}'))
    )
    assert out == "error: TaskError: container refused"


# --- recover(): the branches the retry test does not reach -----------------


class _StatusError(Exception):
    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


def test_recover_context_full_delegates_to_shorten():
    session = RetrySession()
    messages = [_tool("a" * 3000)]
    exc = _StatusError("context length exceeded for this model", 400)
    result = asyncio.run(serve.recover(session, messages, exc, iter([0]), 240))
    assert result is True
    # shorten() ran in place: the long tool result was cut to CUT_KEEP.
    assert messages[0]["content"].startswith("a" * serve.CUT_KEEP)


def test_recover_non_retryable_status_returns_false():
    session = RetrySession()
    exc = _StatusError("unauthorized", 401)
    result = asyncio.run(serve.recover(session, [], exc, iter([0]), 240))
    assert result is False


def test_recover_400_without_context_wording_returns_false():
    session = RetrySession()
    exc = _StatusError("bad request: unknown field", 400)
    result = asyncio.run(serve.recover(session, [], exc, iter([0]), 240))
    assert result is False


def test_recover_exhausted_waits_returns_false():
    session = RetrySession()
    exc = _StatusError("slow down", 429)
    result = asyncio.run(serve.recover(session, [], exc, iter([]), 240))
    assert result is False


# --- recover(): the retry wait is capped at the wrap-up deadline ---------
#
# serve.py:273 never ran under coverage: when time_left() exceeds the
# wrap-up deadline, the wait is capped to left - until so the retry still
# leaves the wrap-up window intact. recover() sleeps for real, so the
# tests replace asyncio.sleep with a recording fake.


class CappedSession(StubSession):
    def __init__(self, left):
        super().__init__()
        self._left = left

    def time_left(self):
        return self._left


def _record_sleep(monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(serve.asyncio, "sleep", fake_sleep)
    return sleeps


def test_recover_caps_wait_at_wrap_up_deadline(monkeypatch, tmp_path):
    target = tmp_path / "trace.jsonl"
    monkeypatch.setattr(serve, "TRACE_FILE", str(target))
    sleeps = _record_sleep(monkeypatch)
    session = CappedSession(left=1000)
    exc = _StatusError("slow down", 429)
    # The scheduled wait (900 s) would run past the wrap-up deadline
    # (1000 - 240 = 760 s), so it is capped to 760.
    result = asyncio.run(serve.recover(session, [], exc, iter([900]), 240))
    assert result is True
    assert sleeps == [760]
    assert session.logs == ["model call failed (slow down); again in 760 s"]
    records = _trace_lines(target)
    assert records[0]["event"] == "retry"
    assert records[0]["wait_sec"] == 760


def test_recover_retries_immediately_inside_wrap_up_window(monkeypatch):
    sleeps = _record_sleep(monkeypatch)
    session = CappedSession(left=100)
    exc = _StatusError("slow down", 429)
    # 100 s left is inside the 240 s wrap-up deadline, so the wait is
    # capped to zero: the retry is immediate, leaving the remaining
    # time for the wrap-up call instead of sleeping through it.
    result = asyncio.run(serve.recover(session, [], exc, iter([5]), 240))
    assert result is True
    assert sleeps == [0]
    assert session.logs == ["model call failed (slow down); again in 0 s"]


def test_recover_long_wait_inside_window_does_not_outlast_deadline(
    monkeypatch,
):
    sleeps = _record_sleep(monkeypatch)
    session = CappedSession(left=30)
    exc = _StatusError("slow down", 429)
    # A 120 s scheduled wait with 30 s left used to sleep past the
    # task deadline, so the retry never happened; it is immediate now.
    result = asyncio.run(serve.recover(session, [], exc, iter([120]), 240))
    assert result is True
    assert sleeps == [0]


# --- import-time HARNESS_TRACE_FILE --------------------------------------
#
# serve.py reads HARNESS_TRACE_FILE at import time (like MODEL_NAME), so
# the tests monkeypatch serve.TRACE_FILE instead — a regression in the env
# reading itself would pass unnoticed. These tests import serve in a fresh
# interpreter to check the env reading directly.


def _trace_flag_in_fresh_interpreter(env_overrides):
    import os
    import subprocess
    import sys

    env = dict(os.environ)
    env.update(
        {
            "MODEL_NAME": "smoke-test",
            "OPENAI_API_KEY": "smoke-test",
        }
    )
    env.update(env_overrides)
    proc = subprocess.run(
        [sys.executable, "-c", "import serve; print(repr(serve.TRACE_FILE))"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def test_trace_file_env_is_read_at_import_time(tmp_path):
    trace_path = tmp_path / "run.jsonl"
    assert _trace_flag_in_fresh_interpreter(
        {"HARNESS_TRACE_FILE": str(trace_path)}
    ) == repr(str(trace_path))


def test_trace_file_defaults_to_none_when_env_unset(monkeypatch):
    monkeypatch.delenv("HARNESS_TRACE_FILE", raising=False)
    assert _trace_flag_in_fresh_interpreter({}) == "None"


# MODEL_NAME is the other import-time env read, and local-run.md documents
# it as required: the import must fail loudly when it is missing, so a
# local run with only a key set dies at startup instead of later, mid-task.
def test_model_name_is_required_at_import_time():
    import os
    import subprocess
    import sys

    env = dict(os.environ)
    env.pop("MODEL_NAME", None)
    env["OPENAI_API_KEY"] = "smoke-test"
    proc = subprocess.run(
        [sys.executable, "-c", "import serve"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode != 0
    assert "KeyError: 'MODEL_NAME'" in proc.stderr


# --- __main__: the shipped entry point boots --------------------------------
#
# serve.py's only uncovered line was the `if __name__ == "__main__"` block:
# it starts the real server, so no unit test could reach it. This test runs
# `python serve.py` as a subprocess with dummy credentials, waits for the
# listening line, then terminates it — proving the entry point boots.


def test_main_entry_point_starts_listening():
    import os
    import select
    import signal
    import socket
    import subprocess
    import sys
    from pathlib import Path

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = {
        **os.environ,
        "MODEL_NAME": "smoke-test",
        "OPENAI_API_KEY": "dummy",
        "PORT": str(port),
    }
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve().parent.parent / "serve.py")],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    try:
        ready, _, _ = select.select([proc.stdout], [], [], 10)
        assert ready, "serve.py printed nothing within 10 s"
        assert proc.stdout.readline().strip() == f"listening on {port}"
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    assert proc.returncode == -signal.SIGTERM
