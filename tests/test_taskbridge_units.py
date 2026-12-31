"""Offline unit tests for the pure helpers in taskbridge.py.

These cover the protocol's limit logic — the pieces a wrong value in a
task message can reach before any network or subprocess is involved:
parsing tool arguments (`positive_int`), clamping timeouts (`_seconds`),
capping the final message (`_final`), framing (`_frame`), validating
text fields (`_text`), splitting the remaining time budget
(`time_share`), and the MCP server allow-list (`mcp_allows`). Run with:

    python -m pytest tests/ -q

Unlike serve.py, taskbridge.py reads nothing from the environment at
import time, so no dummy credentials are needed for these tests.
"""

import asyncio
import base64
import itertools
import json
import sys

import pytest

import taskbridge
from taskbridge import TaskError


# --- positive_int() ----------------------------------------------------


def test_positive_int_passthrough_int():
    assert taskbridge.positive_int(7, 3) == 7


def test_positive_int_zero_and_negative_fall_back_to_default():
    # A model passing 0 to mean "no limit" gets the default, not 1.
    assert taskbridge.positive_int(0, 3) == 3
    assert taskbridge.positive_int(-5, 3) == 3


def test_positive_int_booleans_and_none_fall_back():
    assert taskbridge.positive_int(True, 3) == 3
    assert taskbridge.positive_int(False, 3) == 3
    assert taskbridge.positive_int(None, 3) == 3


def test_positive_int_rounds_fractions_up():
    assert taskbridge.positive_int(2.1, 3) == 3
    assert taskbridge.positive_int(2.0, 3) == 2
    assert taskbridge.positive_int("7", 3) == 7
    assert taskbridge.positive_int("2.5", 3) == 3


def test_positive_int_unparseable_falls_back():
    assert taskbridge.positive_int("lots", 3) == 3
    assert taskbridge.positive_int([5], 3) == 3
    assert taskbridge.positive_int(float("inf"), 3) == 3
    assert taskbridge.positive_int(float("nan"), 3) == 3


def test_positive_int_huge_int_does_not_overflow():
    # An int past float range stays an int; float() would raise OverflowError.
    assert taskbridge.positive_int(10**400, 3) == 10**400


def test_positive_int_cap_clamps():
    assert taskbridge.positive_int(100, 3, cap=10) == 10
    assert taskbridge.positive_int(5, 3, cap=10) == 5
    # The cap applies after the default fallback too.
    assert taskbridge.positive_int(0, 50, cap=10) == 10


# --- _seconds() --------------------------------------------------------


def test_seconds_none_is_the_default():
    assert taskbridge._seconds(None) == 120


def test_seconds_int_and_float():
    assert taskbridge._seconds(30) == 30
    assert taskbridge._seconds(2.9) == 2  # truncated, not rounded


def test_seconds_clamped_to_one_and_max():
    assert taskbridge._seconds(0) == 1
    assert taskbridge._seconds(-10) == 1
    assert taskbridge._seconds(10**18) == taskbridge.MAX_TIMEOUT_SEC
    assert taskbridge._seconds(taskbridge.MAX_TIMEOUT_SEC) == 600


def test_seconds_rejects_non_numbers():
    for bad in (True, "30", [30], float("inf"), float("nan")):
        with pytest.raises(TaskError):
            taskbridge._seconds(bad)


# --- _final() ----------------------------------------------------------


def test_final_short_text_unchanged():
    assert taskbridge._final("done") == "done"
    assert taskbridge._final("x" * taskbridge.MAX_FINAL_CHARS) == (
        "x" * taskbridge.MAX_FINAL_CHARS
    )


def test_final_long_text_truncated_with_marker():
    text = "y" * (taskbridge.MAX_FINAL_CHARS + 100)
    out = taskbridge._final(text)
    assert out.startswith("y" * taskbridge.MAX_FINAL_CHARS)
    assert out.endswith("[... the rest of this message was cut]")
    assert len(out) == taskbridge.MAX_FINAL_CHARS + len(
        "\n[... the rest of this message was cut]"
    )


# --- _frame() ----------------------------------------------------------


def test_frame_serializes_small_message():
    message = {"type": "log", "text": "hello"}
    assert taskbridge._frame(message) == json.dumps(message)


def test_frame_rejects_oversize_message():
    big = {"type": "exec", "command": "x" * (taskbridge.MAX_FRAME + 1)}
    with pytest.raises(TaskError) as excinfo:
        taskbridge._frame(big)
    # An exec frame hints at writing a script instead of inlining it.
    assert "write a long script" in str(excinfo.value)


def test_frame_rejects_oversize_non_exec_message_without_exec_hint():
    big = {"type": "log", "text": "x" * (taskbridge.MAX_FRAME + 1)}
    with pytest.raises(TaskError) as excinfo:
        taskbridge._frame(big)
    assert "send less" in str(excinfo.value)


# --- _text() -----------------------------------------------------------


def test_text_accepts_plain_string():
    assert taskbridge._text("command", "ls -la") == "ls -la"


def test_text_rejects_empty_and_non_strings():
    for bad in ("", None, 42, b"bytes"):
        with pytest.raises(TaskError):
            taskbridge._text("command", bad)


def test_text_rejects_nul_byte():
    with pytest.raises(TaskError):
        taskbridge._text("command", "a\x00b")


def test_text_rejects_unpaired_surrogate():
    with pytest.raises(TaskError):
        taskbridge._text("command", "a\ud800b")


# --- time_share() ------------------------------------------------------


def test_time_share_none_left_is_unlimited():
    assert taskbridge.time_share(None, 60) is None


def test_time_share_keeps_full_reserve_when_plenty_left():
    # 100s left, reserve 10s: the reserve is under 25% of what is left.
    assert taskbridge.time_share(100, 10) == 90


def test_time_share_shrinks_reserve_when_little_left():
    # 20s left, reserve 10s: holding back 10s would be half the budget,
    # so the reserve shrinks to 25% of what is left (5s).
    assert taskbridge.time_share(20, 10) == 15


def test_time_share_custom_fraction():
    assert taskbridge.time_share(100, 90, fraction=0.5) == 50


def test_time_share_zero_or_negative_left_spends_nothing():
    assert taskbridge.time_share(0, 10) == 0
    assert taskbridge.time_share(-5, 10) == 0


# --- mcp_allows() ------------------------------------------------------


def _servers(*urls):
    return [{"url": url} for url in urls]


def test_mcp_allows_exact_server_url():
    assert taskbridge.mcp_allows(
        "https://mcp.example.com/sse", _servers("https://mcp.example.com/sse")
    )


def test_mcp_allows_query_string_after_base():
    assert taskbridge.mcp_allows(
        "https://mcp.example.com/sse?token=abc",
        _servers("https://mcp.example.com/sse"),
    )


def test_mcp_allows_subpath_beneath_server():
    assert taskbridge.mcp_allows(
        "https://mcp.example.com/sse/tools/list",
        _servers("https://mcp.example.com/sse"),
    )


def test_mcp_allows_rejects_other_hosts_and_prefix_tricks():
    servers = _servers("https://mcp.example.com/sse")
    assert not taskbridge.mcp_allows("https://evil.example.com/sse", servers)
    # A sibling path that merely shares a prefix is not beneath the server.
    assert not taskbridge.mcp_allows(
        "https://mcp.example.com/sse-evil", servers
    )
    assert not taskbridge.mcp_allows("https://mcp.example.com/other", servers)


def test_mcp_allows_rejects_traversal_and_encoded_separators():
    servers = _servers("https://mcp.example.com/sse")
    assert not taskbridge.mcp_allows(
        "https://mcp.example.com/sse/../secret", servers
    )
    assert not taskbridge.mcp_allows(
        "https://mcp.example.com/sse/./tools", servers
    )
    assert not taskbridge.mcp_allows(
        "https://mcp.example.com/sse%2ftools", servers
    )
    assert not taskbridge.mcp_allows(
        "https://mcp.example.com/sse%5ctools", servers
    )
    assert not taskbridge.mcp_allows(
        "https://mcp.example.com/sse\\tools", servers
    )
    assert not taskbridge.mcp_allows(
        "https://mcp.example.com/sse;param", servers
    )


def test_mcp_allows_rejects_unparseable_url():
    assert not taskbridge.mcp_allows(
        "http://[::1", _servers("http://[::1")
    )


def test_mcp_allows_empty_server_list_and_empty_url():
    assert not taskbridge.mcp_allows("https://mcp.example.com/sse", [])
    assert not taskbridge.mcp_allows(
        "https://mcp.example.com/sse", [{"url": ""}]
    )


# --- mcp_target() ------------------------------------------------------


def test_mcp_target_unchanged_without_tail_or_query():
    url = "https://mcp.example.com/sse"
    assert taskbridge.mcp_target(url, "", "") == url


def test_mcp_target_appends_tail():
    assert taskbridge.mcp_target(
        "https://mcp.example.com/sse", "tools/list", ""
    ) == "https://mcp.example.com/sse/tools/list"


def test_mcp_target_strips_trailing_slash_before_tail():
    assert taskbridge.mcp_target(
        "https://mcp.example.com/sse/", "tools", ""
    ) == "https://mcp.example.com/sse/tools"


def test_mcp_target_attaches_query():
    assert taskbridge.mcp_target(
        "https://mcp.example.com/sse", "", "token=abc"
    ) == "https://mcp.example.com/sse?token=abc"


def test_mcp_target_tail_and_query_together():
    assert taskbridge.mcp_target(
        "https://mcp.example.com/sse", "tools", "token=abc"
    ) == "https://mcp.example.com/sse/tools?token=abc"


def test_mcp_target_keeps_port_and_path():
    assert taskbridge.mcp_target(
        "http://127.0.0.1:9000/mcp", "call", ""
    ) == "http://127.0.0.1:9000/mcp/call"


def test_mcp_target_rejects_adding_to_a_url_with_its_own_query():
    url = "https://mcp.example.com/sse?token=abc"
    with pytest.raises(TaskError):
        taskbridge.mcp_target(url, "tools", "")
    with pytest.raises(TaskError):
        taskbridge.mcp_target(url, "", "other=1")
    # But the URL itself, unchanged, is fine.
    assert taskbridge.mcp_target(url, "", "") == url


# --- _fields() ---------------------------------------------------------


def test_fields_parses_name_value_pairs():
    assert taskbridge._fields(
        ["Content-Type: application/json", "X-Custom:  spaced  "]
    ) == [("Content-Type", "application/json"), ("X-Custom", "spaced")]


def test_fields_empty_list_and_colons_in_value():
    assert taskbridge._fields([]) == []
    assert taskbridge._fields(["X-Time: 12:30:00"]) == [("X-Time", "12:30:00")]


def test_fields_rejects_line_without_colon():
    with pytest.raises(taskbridge.BadRequest) as excinfo:
        taskbridge._fields(["Content-Type application/json"])
    assert excinfo.value.status == 400


def test_fields_rejects_folded_line():
    # A line starting with a space is a folded continuation, not a header.
    with pytest.raises(taskbridge.BadRequest):
        taskbridge._fields([" continued-value"])


def test_fields_rejects_invalid_token_name():
    with pytest.raises(taskbridge.BadRequest):
        taskbridge._fields(["Bad Name: x"])
    with pytest.raises(taskbridge.BadRequest):
        taskbridge._fields([": x"])


def test_fields_rejects_control_characters_in_value():
    with pytest.raises(taskbridge.BadRequest):
        taskbridge._fields(["X-Bad: a\x01b"])
    with pytest.raises(taskbridge.BadRequest):
        taskbridge._fields(["X-Bad: a\x7fb"])


# --- Session request validation ------------------------------------------
#
# exec / read_file / write_file validate their arguments through _text,
# _seconds, and positive_int before any frame is sent. These tests drive a
# stub session (no websocket) that records every frame it would send and
# answers with a canned result, proving a malformed call never reaches
# the wire.


class _StubSession(taskbridge.Session):
    """A Session with no websocket: records frames, answers them itself."""

    def __init__(self):
        # Bypass Session.__init__ (needs a websocket and a task dict).
        self.cancelled = asyncio.Event()
        self._ids = itertools.count(1)
        self._waiting: dict = {}
        self._lock = asyncio.Lock()
        self.sent_frames: list[str] = []
        self.result: dict = {"ok": True}

    async def _send(self, frame: str) -> None:
        self.sent_frames.append(frame)
        rid = json.loads(frame)["id"]
        self._waiting[rid].set_result(self.result)


def _run(coro):
    return asyncio.run(coro)


async def _exec(session, *args, **kwargs):
    return await session.exec(*args, **kwargs)


def test_session_exec_rejects_empty_command_without_sending():
    session = _StubSession()
    with pytest.raises(TaskError):
        _run(_exec(session, ""))
    assert session.sent_frames == []


def test_session_exec_rejects_nul_command_without_sending():
    session = _StubSession()
    with pytest.raises(TaskError):
        _run(_exec(session, "ls\x00"))
    assert session.sent_frames == []


def test_session_exec_rejects_bad_timeout_without_sending():
    session = _StubSession()
    with pytest.raises(TaskError):
        _run(_exec(session, "ls", timeout_sec="soon"))
    assert session.sent_frames == []


def test_session_exec_clamps_timeout_and_sends_it():
    session = _StubSession()
    _run(_exec(session, "ls", timeout_sec=0))
    assert len(session.sent_frames) == 1
    frame = json.loads(session.sent_frames[0])
    assert frame["type"] == "exec"
    assert frame["command"] == "ls"
    assert frame["timeout_sec"] == 1


def test_session_read_file_rejects_empty_path_without_sending():
    session = _StubSession()
    with pytest.raises(TaskError):
        _run(session.read_file(""))
    assert session.sent_frames == []


def test_session_read_file_decodes_canned_result():
    session = _StubSession()
    session.result = {
        "ok": True,
        "content_b64": base64.b64encode(b"hello").decode(),
        "size": 5,
        "truncated": False,
    }
    assert _run(session.read_file("input.txt")) == b"hello"
    assert len(session.sent_frames) == 1


def test_session_write_file_rejects_bad_path_and_data_without_sending():
    session = _StubSession()
    with pytest.raises(TaskError):
        _run(session.write_file("", b"data"))
    with pytest.raises(TaskError):
        _run(session.write_file("out.txt", 42))
    assert session.sent_frames == []


def test_session_write_file_returns_reported_size():
    session = _StubSession()
    session.result = {"ok": True, "size": 4}
    assert _run(session.write_file("out.txt", b"data")) == 4
    assert len(session.sent_frames) == 1


# --- MCPClient.messages() ----------------------------------------------
#
# The static parser behind every MCP response: a plain JSON body, a JSON
# array, or an SSE stream of data: blocks. No test referenced it at all.


def test_messages_plain_json_object():
    body = '{"jsonrpc": "2.0", "id": 1, "result": {"ok": true}}'
    assert taskbridge.MCPClient.messages(body) == [
        {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}
    ]


def test_messages_json_array_and_non_dict_entries_filtered():
    body = '[{"id": 1}, "not-a-message", 42, {"id": 2}]'
    assert taskbridge.MCPClient.messages(body) == [{"id": 1}, {"id": 2}]


def test_messages_single_sse_data_block():
    body = 'event: message\ndata: {"jsonrpc": "2.0", "id": 1, "result": {}}\n\n'
    assert taskbridge.MCPClient.messages(body) == [
        {"jsonrpc": "2.0", "id": 1, "result": {}}
    ]


def test_messages_multiple_sse_blocks():
    body = (
        'data: {"id": 1}\n\n'
        'data: {"id": 2}\n\n'
    )
    assert taskbridge.MCPClient.messages(body) == [{"id": 1}, {"id": 2}]


def test_messages_sse_multiline_data_joined():
    # Two data: lines in one block join with a newline into one JSON value.
    body = 'data: {"id": 1,\ndata: "result": {}}\n\n'
    assert taskbridge.MCPClient.messages(body) == [
        {"id": 1, "result": {}}
    ]


def test_messages_sse_unparseable_chunk_skipped():
    body = 'data: not json\n\ndata: {"id": 1}\n\n'
    assert taskbridge.MCPClient.messages(body) == [{"id": 1}]


def test_messages_sse_block_without_data_skipped():
    body = 'event: ping\n\n: a comment\n\ndata: {"id": 1}\n\n'
    assert taskbridge.MCPClient.messages(body) == [{"id": 1}]


def test_messages_empty_and_whitespace_body():
    assert taskbridge.MCPClient.messages("") == []
    assert taskbridge.MCPClient.messages("  \n\n ") == []


# --- _chunked() ----------------------------------------------------------
#
# The Relay's chunked-transfer reader: chunk sizes, extensions, trailers,
# and the malformed-framing rejections. Fed through a real StreamReader.


async def _chunked_bytes(data: bytes) -> bytes:
    # The reader must be created inside the running loop: asyncio.run()
    # closes the thread's loop, so a reader built in the test body has
    # no loop to attach to.
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    return await taskbridge._chunked(reader)


def test_chunked_multi_chunk_with_extension_and_trailer():
    data = b"5;ext=1\r\nhello\r\n3\r\nbye\r\n0\r\nX-Trailer: v\r\n\r\n"
    assert _run(_chunked_bytes(data)) == b"hellobye"


def test_chunked_empty_body():
    assert _run(_chunked_bytes(b"0\r\n\r\n")) == b""


def test_chunked_rejects_malformed_chunk_size_line():
    with pytest.raises(taskbridge.BadRequest) as excinfo:
        _run(_chunked_bytes(b"zz\r\nhello\r\n0\r\n\r\n"))
    assert excinfo.value.status == 400


def test_chunked_rejects_data_not_ending_in_crlf():
    with pytest.raises(taskbridge.BadRequest) as excinfo:
        _run(_chunked_bytes(b"5\r\nhelloXX\r\n0\r\n\r\n"))
    assert excinfo.value.status == 400


def test_chunked_rejects_malformed_trailer():
    with pytest.raises(taskbridge.BadRequest) as excinfo:
        _run(_chunked_bytes(b"1\r\nx\r\n0\r\nNot-A-Header\r\n\r\n"))
    assert excinfo.value.status == 400


def test_chunked_rejects_too_many_trailers():
    trailers = b"".join(b"X-T: v\r\n" for _ in range(101))
    with pytest.raises(taskbridge.BadRequest) as excinfo:
        _run(_chunked_bytes(b"0\r\n" + trailers + b"\r\n"))
    assert excinfo.value.status == 400


def test_chunked_rejects_body_over_max(monkeypatch):
    monkeypatch.setattr(taskbridge, "MAX_BODY", 10)
    with pytest.raises(taskbridge.BadRequest) as excinfo:
        _run(_chunked_bytes(b"14\r\n" + b"x" * 20 + b"\r\n"))
    assert excinfo.value.status == 413


async def _chunked_bytes_limited(data: bytes, limit: int) -> bytes:
    # A reader with a small limit, so readuntil() raises LimitOverrunError
    # on lines longer than `limit` — the two over-long-line branches.
    reader = asyncio.StreamReader(limit=limit)
    reader.feed_data(data)
    reader.feed_eof()
    return await taskbridge._chunked(reader)


def test_chunked_rejects_chunk_size_line_over_limit():
    # taskbridge.py:1313-1314 never ran under coverage: a chunk-size line
    # longer than the reader limit is a malformed chunk-size line.
    with pytest.raises(taskbridge.BadRequest) as excinfo:
        _run(_chunked_bytes_limited(b"12345678901\r\n", limit=10))
    assert excinfo.value.status == 400
    assert "malformed chunk-size line" in str(excinfo.value)


def test_chunked_rejects_trailer_line_over_limit():
    # taskbridge.py:1329-1330 never ran under coverage: a trailer line
    # longer than the reader limit is rejected the same way. The zero-size
    # chunk ends the chunk loop; the long line is then read as a trailer.
    with pytest.raises(taskbridge.BadRequest) as excinfo:
        _run(
            _chunked_bytes_limited(
                b"5\r\nhello\r\n0\r\n" + b"x" * 20 + b"\r\n\r\n", limit=10
            )
        )
    assert excinfo.value.status == 400
    assert "a trailer line that is too long" in str(excinfo.value)


# --- lines() -------------------------------------------------------------
#
# run_process streams subprocess output through this async generator,
# which skips oversized lines and yields a trailing partial line. Neither
# behavior had a test; the reader, like _chunked's, is built inside the
# running loop.


async def _collect_lines(chunks, max_line=taskbridge.MAX_LINE):
    reader = asyncio.StreamReader()
    for chunk in chunks:
        reader.feed_data(chunk)
    reader.feed_eof()
    return [line async for line in taskbridge.lines(reader, max_line)]


def test_lines_yields_lines_without_newlines():
    assert _run(_collect_lines([b"one\ntwo\nthree\n"])) == [
        b"one",
        b"two",
        b"three",
    ]


def test_lines_splits_across_chunks():
    assert _run(_collect_lines([b"on", b"e\ntw", b"o\n"])) == [
        b"one",
        b"two",
    ]


def test_lines_skips_oversized_line_and_resumes():
    assert _run(_collect_lines([b"ok\ntoolongline\nfine\n"], max_line=5)) == [
        b"ok",
        b"fine",
    ]


def test_lines_line_exactly_at_max_is_kept():
    assert _run(_collect_lines([b"12345\n"], max_line=5)) == [b"12345"]


def test_lines_yields_trailing_partial_line():
    assert _run(_collect_lines([b"done\npartial"])) == [b"done", b"partial"]


def test_lines_empty_stream_yields_nothing():
    assert _run(_collect_lines([b""])) == []
    assert _run(_collect_lines([])) == []


# --- _read_request() HTTP parsing ----------------------------------------
#
# taskbridge.py:1246-1293 never ran under coverage: the Relay's request
# parser — request line, header validation, Content-Length /
# Transfer-Encoding / Expect handling, and the 100-continue handshake —
# had no test. Fed through a real StreamReader and a recording writer.


class _RecordingWriter:
    """A stream-writer stand-in that records what is written to it."""

    def __init__(self):
        self.written: list[bytes] = []

    def write(self, data: bytes) -> None:
        self.written.append(data)

    async def drain(self) -> None:
        pass


async def _parse_request(data: bytes):
    # The reader must be created inside the running loop: asyncio.run()
    # closes the thread's loop, so a reader built in the test body has
    # no loop to attach to.
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    writer = _RecordingWriter()
    return await taskbridge._read_request(reader, writer), writer


def _bad_request(data: bytes):
    with pytest.raises(taskbridge.BadRequest) as caught:
        _run(_parse_request(data))
    return caught.value


def test_read_request_parses_content_length_body():
    (method, path, query, headers, body), _writer = _run(
        _parse_request(
            b"POST /mcp/x HTTP/1.1\r\nContent-Length: 5\r\nX-A: b\r\n\r\nhello"
        )
    )
    assert (method, path, query) == ("POST", "/mcp/x", "")
    assert headers == {"Content-Length": "5", "X-A": "b"}
    assert body == b"hello"


def test_read_request_lowercases_method_and_splits_query():
    (method, path, query, _headers, body), _writer = _run(
        _parse_request(b"get /p?q=1&r=2 HTTP/1.0\r\n\r\n")
    )
    assert (method, path, query) == ("GET", "/p", "q=1&r=2")
    assert body == b""


def test_read_request_rejects_bad_request_line():
    err = _bad_request(b"GARBAGE\r\n\r\n")
    assert err.status == 400
    assert str(err) == "not an HTTP/1.x request line"


def test_read_request_rejects_both_length_and_chunked():
    err = _bad_request(
        b"POST /x HTTP/1.1\r\nContent-Length: 5\r\n"
        b"Transfer-Encoding: chunked\r\n\r\nhello"
    )
    assert err.status == 400
    assert "both Content-Length and Transfer-Encoding" in str(err)


def test_read_request_rejects_transfer_encoding_other_than_chunked():
    err = _bad_request(
        b"POST /x HTTP/1.1\r\nTransfer-Encoding: gzip\r\n\r\nhello"
    )
    assert err.status == 400
    assert "Transfer-Encoding other than chunked" in str(err)


def test_read_request_rejects_malformed_content_length():
    err = _bad_request(
        b"POST /x HTTP/1.1\r\nContent-Length: 5\r\nContent-Length: 6\r\n\r\nhello"
    )
    assert err.status == 400
    assert "a malformed Content-Length" in str(err)


def test_read_request_answers_expect_100_continue():
    (method, _path, _query, _headers, body), writer = _run(
        _parse_request(
            b"POST /x HTTP/1.1\r\nContent-Length: 5\r\n"
            b"Expect: 100-continue\r\n\r\nhello"
        )
    )
    assert method == "POST"
    assert body == b"hello"
    assert writer.written == [b"HTTP/1.1 100 Continue\r\n\r\n"]


def test_read_request_rejects_expect_with_oversize_body():
    err = _bad_request(
        b"POST /x HTTP/1.1\r\nContent-Length: 67108865\r\n"
        b"Expect: 100-continue\r\n\r\n"
    )
    assert err.status == 417
    assert "larger than 64 MiB" in str(err)


def test_read_request_rejects_body_over_max():
    err = _bad_request(b"POST /x HTTP/1.1\r\nContent-Length: 67108865\r\n\r\n")
    assert err.status == 413
    assert "larger than 64 MiB" in str(err)


def test_read_request_rejects_head_over_max():
    err = _bad_request(b"x" * 70000)
    assert err.status == 400
    assert "larger than 64 KiB" in str(err)


def test_read_request_reads_chunked_body():
    (_method, _path, _query, _headers, body), _writer = _run(
        _parse_request(
            b"POST /x HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"5\r\nhello\r\n0\r\n\r\n"
        )
    )
    assert body == b"hello"


# --- Session.read_file() error branches --------------------------------
#
# The happy path (base64 decode) is tested above; the two failures a real
# read hits — the evaluator reporting an error, and a file over the 10 MB
# single-read limit — had no test proving they raise TaskError.


def test_session_read_file_error_result_raises():
    session = _StubSession()
    session.result = {"ok": False, "error": "no such file"}
    with pytest.raises(TaskError, match="no such file"):
        _run(session.read_file("missing.txt"))


def test_session_read_file_truncated_result_raises_with_size():
    session = _StubSession()
    session.result = {
        "ok": True,
        "content_b64": base64.b64encode(b"hello").decode(),
        "size": 10_000_001,
        "truncated": True,
    }
    with pytest.raises(TaskError, match="10000001"):
        _run(session.read_file("big.bin"))


# --- Session.write_file() chunking --------------------------------------
#
# write_file splits data into WRITE_CHUNK parts and sets append on every
# part after the first; the only existing test sends one small write, so
# the multi-part path — and the size taken from the last part — was
# untested. WRITE_CHUNK is patched small to exercise it cheaply.


def test_session_write_file_splits_into_chunks_with_append(monkeypatch):
    monkeypatch.setattr(taskbridge, "WRITE_CHUNK", 3)
    session = _StubSession()
    session.result = {"ok": True, "size": 7}
    assert _run(session.write_file("out.txt", b"abcdefg")) == 7
    assert len(session.sent_frames) == 3
    frames = [json.loads(f) for f in session.sent_frames]
    assert [f["append"] for f in frames] == [False, True, True]
    assert b"".join(
        base64.b64decode(f["content_b64"]) for f in frames
    ) == b"abcdefg"
    assert all(f["path"] == "out.txt" for f in frames)


def test_session_write_file_empty_data_sends_one_empty_chunk(monkeypatch):
    monkeypatch.setattr(taskbridge, "WRITE_CHUNK", 3)
    session = _StubSession()
    session.result = {"ok": True, "size": 0}
    assert _run(session.write_file("empty.txt", b"")) == 0
    assert len(session.sent_frames) == 1
    frame = json.loads(session.sent_frames[0])
    assert frame["append"] is False
    assert base64.b64decode(frame["content_b64"]) == b""


def test_session_write_file_failed_part_raises():
    session = _StubSession()
    session.result = {"ok": False, "error": "disk full"}
    with pytest.raises(TaskError, match="disk full"):
        _run(session.write_file("out.txt", b"data"))


# --- Session.http() validation ------------------------------------------
#
# http() validates the URL against the task's MCP servers, the method,
# header types, and body type and size — all before any frame is sent.
# None of those rejections had a test. The stub gains the mcp_servers
# list a real Session carries.


def _http_session():
    session = _StubSession()
    session.mcp_servers = [{"url": "https://mcp.example.com/sse"}]
    session.result = {
        "ok": True,
        "status": 200,
        "headers": {"X-A": "b"},
        "body_b64": base64.b64encode(b"hi").decode(),
        "truncated": False,
    }
    return session


def test_session_http_rejects_url_outside_mcp_servers():
    session = _http_session()
    with pytest.raises(TaskError, match="not one of the task's MCP servers"):
        _run(session.http("https://evil.example.com/sse", "POST"))
    assert session.sent_frames == []


def test_session_http_rejects_unknown_method():
    session = _http_session()
    with pytest.raises(TaskError, match="the method is one of"):
        _run(
            session.http("https://mcp.example.com/sse", "BREW")
        )
    assert session.sent_frames == []


def test_session_http_rejects_bad_headers():
    session = _http_session()
    with pytest.raises(TaskError):
        _run(
            session.http(
                "https://mcp.example.com/sse", "POST", headers={"X-A": 1}
            )
        )
    with pytest.raises(TaskError):
        _run(
            session.http(
                "https://mcp.example.com/sse", "POST", headers=["X-A"]
            )
        )
    assert session.sent_frames == []


def test_session_http_rejects_header_value_with_nul():
    # taskbridge.py:359 never ran under coverage: each header is passed
    # through _text, so a NUL in a header value is rejected before any
    # frame is sent — the dict-shape check above cannot catch it.
    session = _http_session()
    with pytest.raises(TaskError, match="holds a NUL byte"):
        _run(
            session.http(
                "https://mcp.example.com/sse",
                "POST",
                headers={"X-A": "bad\x00value"},
            )
        )
    assert session.sent_frames == []


def test_session_http_rejects_non_bytes_body():
    session = _http_session()
    with pytest.raises(TaskError, match="the body is bytes"):
        _run(session.http("https://mcp.example.com/sse", "POST", body="hi"))
    assert session.sent_frames == []


def test_session_http_rejects_oversize_body(monkeypatch):
    monkeypatch.setattr(taskbridge, "MAX_HTTP_BYTES", 4)
    session = _http_session()
    with pytest.raises(TaskError, match="over the 4"):
        _run(
            session.http(
                "https://mcp.example.com/sse", "POST", body=b"toolarge"
            )
        )
    assert session.sent_frames == []


def test_session_http_error_result_raises():
    session = _http_session()
    session.result = {"ok": False, "error": "server refused"}
    with pytest.raises(TaskError, match="server refused"):
        _run(session.http("https://mcp.example.com/sse", "POST"))


def test_session_http_returns_decoded_reply_and_uppercases_method():
    session = _http_session()
    reply = _run(
        session.http("https://mcp.example.com/sse", "get", body=b"")
    )
    assert reply == {
        "status": 200,
        "headers": {"X-A": "b"},
        "body": b"hi",
        "truncated": False,
    }
    frame = json.loads(session.sent_frames[0])
    assert frame["method"] == "GET"
    assert frame["url"] == "https://mcp.example.com/sse"


# --- Session.usage() and Session.log() -----------------------------------
#
# Every model call reports usage and every retry logs through these two
# senders, but no test asserted the frame they send — including log()'s
# 20,000-character cap and usage()'s clamping of negative counts to zero.
# A real Session over a recording fake websocket, no evaluator involved.


class _RecordingWs:
    """A websocket stand-in that records every frame sent to it."""

    def __init__(self):
        self.sent: list[str] = []

    async def send(self, frame: str) -> None:
        self.sent.append(frame)


def _live_session():
    ws = _RecordingWs()
    session = taskbridge.Session(ws, {"instruction": "do it"})
    return ws, session


def test_session_log_sends_log_frame():
    ws, session = _live_session()
    _run(session.log("working on it"))
    assert [json.loads(f) for f in ws.sent] == [
        {"type": "log", "text": "working on it"}
    ]


def test_session_log_truncates_at_20000_chars():
    ws, session = _live_session()
    _run(session.log("x" * 20001))
    assert len(json.loads(ws.sent[0])["text"]) == 20000


def test_session_usage_sends_token_counts():
    ws, session = _live_session()
    _run(session.usage("gpt-x", 100, 50, 30))
    assert [json.loads(f) for f in ws.sent] == [
        {
            "type": "usage",
            "model": "gpt-x",
            "input_tokens": 100,
            "output_tokens": 50,
            "cache_read_tokens": 30,
        }
    ]


def test_session_usage_defaults_and_clamps_negatives_to_zero():
    ws, session = _live_session()
    _run(session.usage("gpt-x", -5, -1))
    assert [json.loads(f) for f in ws.sent] == [
        {
            "type": "usage",
            "model": "gpt-x",
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
        }
    ]


# --- Session._read() dispatch --------------------------------------------
#
# The reader loop resolves waiting futures on result frames, skips
# non-JSON frames, stops on cancel, and fails pending requests with
# Cancelled when the socket closes — four behaviors with no test.


class _FrameWs(_RecordingWs):
    """A websocket stand-in that yields a fixed list of frames."""

    def __init__(self, frames):
        super().__init__()
        self._frames = frames

    def __aiter__(self):
        return self._iter()

    async def _iter(self):
        for frame in self._frames:
            yield frame


async def _drive_read(frames, waiting_id=None):
    ws = _FrameWs(frames)
    session = taskbridge.Session(ws, {"instruction": "do it"})
    future = None
    if waiting_id is not None:
        future = asyncio.get_running_loop().create_future()
        session._waiting[waiting_id] = future
    await session._read()
    return future, session


def test_session_read_resolves_matching_result_frame():
    frames = [
        json.dumps({"type": "result", "id": "1", "ok": True}),
        json.dumps({"type": "cancel"}),
    ]
    future, session = _run(_drive_read(frames, waiting_id="1"))
    assert future.done()
    assert future.result() == {"type": "result", "id": "1", "ok": True}
    assert session.cancelled.is_set()


def test_session_read_skips_non_json_frame():
    frames = [
        "not json at all",
        json.dumps({"type": "result", "id": "2", "ok": True}),
        json.dumps({"type": "cancel"}),
    ]
    future, session = _run(_drive_read(frames, waiting_id="2"))
    assert future.done()
    assert future.result()["ok"] is True
    assert session.cancelled.is_set()


def test_session_read_ignores_result_for_unknown_id():
    frames = [
        json.dumps({"type": "result", "id": "99", "ok": True}),
        json.dumps({"type": "cancel"}),
    ]
    future, session = _run(_drive_read(frames, waiting_id="1"))
    # The unknown result is ignored; the cancel then fails the waiter.
    assert future.done()
    with pytest.raises(taskbridge.Cancelled):
        future.result()
    assert session.cancelled.is_set()


def test_session_read_close_fails_pending_requests():
    future, session = _run(_drive_read([], waiting_id="1"))
    assert session.cancelled.is_set()
    assert future.done()
    with pytest.raises(taskbridge.Cancelled):
        future.result()


def test_session_read_ignores_result_for_already_done_future():
    # taskbridge.py:159->139 never ran under branch coverage: _read()
    # guards future.set_result with `if not future.done()`, but no test
    # delivered a result for a future that already completed — an
    # unguarded set_result would raise InvalidStateError and kill the
    # reader.
    async def drive():
        ws = _FrameWs([
            json.dumps({"type": "result", "id": "1", "ok": True}),
            json.dumps({"type": "cancel"}),
        ])
        session = taskbridge.Session(ws, {"instruction": "do it"})
        future = asyncio.get_running_loop().create_future()
        future.set_result({"already": "done"})
        session._waiting["1"] = future
        await session._read()
        return future, session

    future, session = _run(drive())
    assert future.done()
    assert future.result() == {"already": "done"}
    assert session.cancelled.is_set()


def test_session_read_cleanup_leaves_done_future_alone():
    # taskbridge.py:176->175 never ran under branch coverage: the
    # finally block guards future.set_exception(Cancelled()) the same
    # way, but no test ended _read() with an already-done future
    # waiting — it must keep its result instead of failing.
    async def drive():
        ws = _FrameWs([])
        session = taskbridge.Session(ws, {"instruction": "do it"})
        future = asyncio.get_running_loop().create_future()
        future.set_result({"already": "done"})
        session._waiting["1"] = future
        await session._read()
        return future, session

    future, session = _run(drive())
    assert session.cancelled.is_set()
    assert future.done()
    assert future.result() == {"already": "done"}


class _FailingWs(_RecordingWs):
    """A websocket whose iterator raises an unexpected error."""

    def __aiter__(self):
        return self._iter()

    async def _iter(self):
        raise RuntimeError("boom")
        yield  # pragma: no cover - makes this an async generator


def test_session_read_unexpected_error_is_logged_and_releases_waiters(capsys):
    # taskbridge.py:163-167 never ran under coverage: an error from the
    # websocket iterator that is not a clean close is logged to stderr,
    # and pending requests still fail with Cancelled.
    async def drive():
        ws = _FailingWs()
        session = taskbridge.Session(ws, {"instruction": "do it"})
        future = asyncio.get_running_loop().create_future()
        session._waiting["1"] = future
        await session._read()
        return future, session

    future, session = _run(drive())
    assert session.cancelled.is_set()
    assert future.done()
    with pytest.raises(taskbridge.Cancelled):
        future.result()
    assert "stopped reading the evaluator's messages: RuntimeError: boom" in (
        capsys.readouterr().err
    )


# --- Session.request() failure paths -------------------------------------
#
# taskbridge.py:197, 210-216, 242 never ran under coverage: a request on a
# cancelled session raises Cancelled before sending, a ConnectionClosed on
# send becomes Cancelled, and an oversize message raises TaskError at
# _frame. Built on _StubSession, whose _send answers each frame itself.


def test_session_request_on_cancelled_session_raises_without_sending():
    session = _StubSession()
    session.cancelled.set()
    with pytest.raises(taskbridge.Cancelled):
        _run(session.request("exec", command="ls"))
    assert session.sent_frames == []


def test_session_request_oversize_message_raises_without_sending():
    session = _StubSession()
    with pytest.raises(TaskError, match="over the protocol's 16 MiB"):
        _run(session.request("exec", command="x" * (taskbridge.MAX_FRAME + 1)))
    assert session.sent_frames == []


class _RefusingStubSession(_StubSession):
    """A stub whose _send drops the connection immediately."""

    async def _send(self, frame: str) -> None:
        raise taskbridge.ConnectionClosed(None, None)


def test_session_request_closed_connection_on_send_becomes_cancelled():
    session = _RefusingStubSession()
    with pytest.raises(taskbridge.Cancelled):
        _run(session.request("exec", command="ls"))
    assert session.cancelled.is_set()


class _ClosingStubSession(_StubSession):
    """A stub whose _send answers, then drops the connection."""

    async def _send(self, frame: str) -> None:
        await super()._send(frame)  # resolves the waiting future first
        raise taskbridge.ConnectionClosed(None, None)


def test_session_request_closed_connection_after_answer_is_still_cancelled():
    # The reader may already have resolved the future when the send
    # fails; request() reads (and discards) its outcome instead of
    # letting asyncio log it as never retrieved.
    session = _ClosingStubSession()
    with pytest.raises(taskbridge.Cancelled):
        _run(session.request("exec", command="ls"))
    assert session.cancelled.is_set()
    assert len(session.sent_frames) == 1


# --- Relay.mcp_url() and Relay.env() --------------------------------------
#
# Both are pure helpers with real behavior — mcp_url URL-quotes the
# server name into the relay path, env sets TASK_RELAY_URL and merges
# NO_PROXY — and neither had a test. Relay() needs no session for these.


def _relay():
    relay = taskbridge.Relay(None)
    relay.url = "http://127.0.0.1:9000/abc123"
    return relay


def test_relay_mcp_url_quotes_server_name():
    relay = _relay()
    assert relay.mcp_url("my server") == (
        "http://127.0.0.1:9000/abc123/mcp/my%20server/"
    )
    assert relay.mcp_url("a/b") == (
        "http://127.0.0.1:9000/abc123/mcp/a%2Fb/"
    )


def test_relay_env_sets_task_relay_url_and_no_proxy():
    relay = _relay()
    env = relay.env(base={"PATH": "/usr/bin"})
    assert env["TASK_RELAY_URL"] == "http://127.0.0.1:9000/abc123"
    assert env["NO_PROXY"] == "127.0.0.1,localhost"
    assert env["no_proxy"] == "127.0.0.1,localhost"
    assert env["PATH"] == "/usr/bin"


def test_relay_env_prepends_local_to_existing_no_proxy():
    relay = _relay()
    env = relay.env(base={"NO_PROXY": "corp.example"})
    assert env["NO_PROXY"] == "127.0.0.1,localhost,corp.example"
    assert env["no_proxy"] == "127.0.0.1,localhost,corp.example"


def test_relay_env_does_not_mutate_base():
    relay = _relay()
    base = {"PATH": "/usr/bin"}
    relay.env(base=base)
    assert base == {"PATH": "/usr/bin"}


# --- MCPClient.rpc() / initialize() / list_tools() -------------------------
#
# rpc() raises MCPError on a truncated reply, an HTTP status >= 400, a
# JSON-RPC error object, and a body with no matching answer, and captures
# the Mcp-Session-Id header — none of it tested. initialize() and
# list_tools() build on rpc and were untested too. A stub session.http
# answers with canned replies; no network involved.


def _rpc_reply(body, status=200, headers=None, truncated=False):
    return {
        "truncated": truncated,
        "headers": headers or {},
        "status": status,
        "body": body.encode() if isinstance(body, str) else body,
    }


class _HttpStub:
    """A session stand-in whose http() answers from a queue of replies."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls: list[dict] = []

    async def http(self, url, method, headers, body, timeout_sec=120):
        self.calls.append({
            "url": url,
            "method": method,
            "headers": headers,
            "body": json.loads(body),
            "timeout_sec": timeout_sec,
        })
        return self.replies.pop(0)


def _mcp_client(replies, url="https://mcp.example.com/sse"):
    return taskbridge.MCPClient(_HttpStub(replies), url)


def test_mcp_rpc_truncated_reply_raises():
    client = _mcp_client([_rpc_reply("{}", truncated=True)])
    with pytest.raises(taskbridge.MCPError, match="larger than the protocol"):
        _run(client.rpc("tools/list"))


def test_mcp_rpc_http_error_status_raises():
    client = _mcp_client([_rpc_reply("server broke", status=500)])
    with pytest.raises(taskbridge.MCPError, match="HTTP 500"):
        _run(client.rpc("tools/list"))


def test_mcp_rpc_jsonrpc_error_raises():
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "nope"}}
    )
    client = _mcp_client([_rpc_reply(body)])
    with pytest.raises(taskbridge.MCPError, match="nope"):
        _run(client.rpc("tools/list"))


def test_mcp_rpc_no_matching_answer_raises():
    body = json.dumps({"jsonrpc": "2.0", "id": 99, "result": {}})
    client = _mcp_client([_rpc_reply(body)])
    with pytest.raises(taskbridge.MCPError, match="no answer"):
        _run(client.rpc("tools/list"))


def test_mcp_rpc_returns_result_and_captures_session_id():
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": []}})
    client = _mcp_client(
        [_rpc_reply(body, headers={"Mcp-Session-Id": "sess-1"})]
    )
    assert _run(client.rpc("tools/list")) == {"tools": []}
    assert client.headers["Mcp-Session-Id"] == "sess-1"


def test_mcp_rpc_ignores_headers_that_are_not_session_id():
    # taskbridge.py:1057->1056 never ran under branch coverage: the
    # only rpc() header test sends exactly {"Mcp-Session-Id": ...};
    # other headers run the same loop with the `if` false, untested.
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": []}})
    client = _mcp_client([
        _rpc_reply(body, headers={"Content-Type": "application/json"})
    ])
    assert _run(client.rpc("tools/list")) == {"tools": []}
    assert "Mcp-Session-Id" not in client.headers


def test_mcp_rpc_non_dict_result_becomes_empty_dict():
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": ["a"]})
    client = _mcp_client([_rpc_reply(body)])
    assert _run(client.rpc("tools/list")) == {}


def test_mcp_rpc_notify_returns_none_without_id():
    stub = _HttpStub([_rpc_reply("{}")])
    client = taskbridge.MCPClient(stub, "https://mcp.example.com/sse")
    assert _run(client.rpc("notifications/initialized", notify=True)) is None
    assert "id" not in stub.calls[0]["body"]


def test_mcp_initialize_records_version_and_notifies():
    init_body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-03-26"}}
    )
    notify_body = json.dumps({"jsonrpc": "2.0", "result": {}})
    # The notify needs no matching answer; any body parses to no match,
    # and rpc returns None for notify before looking.
    client = _mcp_client([_rpc_reply(init_body), _rpc_reply(notify_body)])
    result = _run(client.initialize())
    assert result == {"protocolVersion": "2025-03-26"}
    assert client.headers["MCP-Protocol-Version"] == "2025-03-26"
    assert client.session.calls[1]["body"]["method"] == (
        "notifications/initialized"
    )


def test_mcp_initialize_falls_back_to_own_version():
    init_body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
    client = _mcp_client(
        [_rpc_reply(init_body), _rpc_reply("{}")]
    )
    _run(client.initialize())
    assert (
        client.headers["MCP-Protocol-Version"] == taskbridge.MCPClient.VERSION
    )


def test_mcp_list_tools_paginates_and_normalizes():
    page1 = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "tools": [
                {
                    "name": "search",
                    "description": "find things",
                    "inputSchema": {"type": "object"},
                },
                {"name": "", "description": "nameless"},
                {"description": "no name at all"},
                {"name": "bare"},
            ],
            "nextCursor": "page2",
        },
    })
    page2 = json.dumps({
        "jsonrpc": "2.0",
        "id": 2,
        "result": {
            "tools": [
                {"name": "fetch", "inputSchema": "not-a-dict"},
            ],
        },
    })
    client = _mcp_client([_rpc_reply(page1), _rpc_reply(page2)])
    tools = _run(client.list_tools())
    assert [t["name"] for t in tools] == ["search", "bare", "fetch"]
    assert tools[0]["description"] == "find things"
    assert tools[0]["inputSchema"] == {"type": "object"}
    assert tools[1]["description"] == ""
    assert tools[1]["inputSchema"] == {}
    assert tools[2]["inputSchema"] == {}
    assert client.session.calls[1]["body"]["params"] == {"cursor": "page2"}


def test_mcp_list_tools_stops_at_max_pages():
    # taskbridge.py:1140->1161 never ran under branch coverage:
    # pagination always ends by break on a missing cursor; a server
    # that keeps returning nextCursor past max_pages has no test
    # proving the loop stops.
    page = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "tools": [{"name": "search"}],
            "nextCursor": "more",
        },
    })
    client = _mcp_client([_rpc_reply(page)])
    tools = _run(client.list_tools(max_pages=1))
    assert [t["name"] for t in tools] == ["search"]
    assert len(client.session.calls) == 1


# --- Session.__init__ construction ---------------------------------------
#
# The constructor parses the deadline from limits.agent_timeout_sec and
# filters mcp_servers to dicts, but every earlier test bypassed it with a
# stub — a non-numeric budget or a malformed server entry had no test
# proving it degrades to "no deadline" / "dropped".


def test_session_init_sets_deadline_from_numeric_budget():
    session = taskbridge.Session(
        None, {"instruction": "do it", "limits": {"agent_timeout_sec": 600}}
    )
    left = session.time_left()
    assert left is not None and 590 < left <= 600


def test_session_init_no_deadline_without_numeric_budget():
    for limits in (None, {}, {"agent_timeout_sec": "600"},
                   {"agent_timeout_sec": 0}, {"agent_timeout_sec": -30}):
        session = taskbridge.Session(
            None, {"instruction": "do it", "limits": limits}
        )
        assert session.deadline is None
        assert session.time_left() is None


def test_session_init_non_dict_limits_become_empty():
    session = taskbridge.Session(
        None, {"instruction": "do it", "limits": ["not", "a", "dict"]}
    )
    assert session.limits == {}


def test_session_init_filters_mcp_servers_to_dicts():
    session = taskbridge.Session(
        None,
        {
            "instruction": "do it",
            "mcp_servers": [
                {"url": "https://mcp.example.com/sse"},
                "not-a-dict",
                None,
                {"url": "https://other.example.com/mcp"},
            ],
        },
    )
    assert session.mcp_servers == [
        {"url": "https://mcp.example.com/sse"},
        {"url": "https://other.example.com/mcp"},
    ]


def test_session_init_non_list_mcp_servers_become_empty():
    session = taskbridge.Session(
        None, {"instruction": "do it", "mcp_servers": "https://x.example.com"}
    )
    assert session.mcp_servers == []


def test_session_init_workdir_defaults_to_root():
    session = taskbridge.Session(None, {"instruction": "do it"})
    assert session.workdir == "/"
    session = taskbridge.Session(
        None, {"instruction": "do it", "workdir": "/app/task"}
    )
    assert session.workdir == "/app/task"


def test_session_init_requires_instruction():
    with pytest.raises(KeyError):
        taskbridge.Session(None, {"workdir": "/app"})


# --- run_process() and _stop() -------------------------------------------
#
# taskbridge.py:1457-1510, 1522-1528 never ran under coverage: the
# subprocess runner — stdin feed, stdout lines to on_line, the stderr
# tail, the exit code, and stopping a runaway process before the task
# deadline — had no test. The runs below are real subprocesses of the
# test interpreter itself, so they need no fixture.


class _ProcSession:
    """The smallest session run_process() needs: time_left() and log()."""

    def __init__(self, left=None):
        self._left = left
        self.logs = []

    def time_left(self):
        return self._left

    async def log(self, text):
        self.logs.append(text)


def test_run_process_reports_exit_code_and_stdout_lines():
    seen = []
    finished = _run(
        taskbridge.run_process(
            [sys.executable, "-c", "print('hi')"],
            _ProcSession(),
            on_line=seen.append,
        )
    )
    assert finished.code == 0
    assert finished.stopped is False
    assert finished.stderr == ""
    assert seen == [b"hi"]


def test_run_process_feeds_stdin_and_collects_stdout():
    seen = []
    finished = _run(
        taskbridge.run_process(
            [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"],
            _ProcSession(),
            stdin=b"abc",
            on_line=seen.append,
        )
    )
    assert finished.code == 0
    assert seen == [b"abc"]


def test_run_process_captures_stderr_tail_and_logs_it():
    session = _ProcSession()
    finished = _run(
        taskbridge.run_process(
            [sys.executable, "-c", "import sys; sys.stderr.write('oops\\n')"],
            session,
        )
    )
    assert finished.code == 0
    assert finished.stderr == "oops"
    assert session.logs == ["oops"]


def test_run_process_does_not_log_a_blank_stderr_line():
    # taskbridge.py:1486->1481 never ran under branch coverage:
    # pump_err() guards session.log() with `if text:`, but every
    # stderr test writes non-blank lines, so a blank line's skip has
    # no test. The blank line still lands in the stderr tail.
    session = _ProcSession()
    finished = _run(
        taskbridge.run_process(
            [sys.executable, "-c",
             "import sys; sys.stderr.write('oops\\n\\n')"],
            session,
        )
    )
    assert finished.code == 0
    assert finished.stderr == "oops\n"
    assert session.logs == ["oops"]


def test_run_process_reports_nonzero_exit_code():
    finished = _run(
        taskbridge.run_process(
            [sys.executable, "-c", "raise SystemExit(3)"], _ProcSession()
        )
    )
    assert finished.code == 3
    assert finished.stopped is False


def test_run_process_stops_before_the_deadline():
    # 2 s left with the 60 s default reserve: run_for is 1.5 s, so the
    # 30 s sleeper is stopped by its process group being killed.
    session = _ProcSession(left=2)
    finished = _run(
        taskbridge.run_process(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            session,
        )
    )
    assert finished.stopped is True
    assert finished.code == -1
    assert any(
        "stopped" in entry and "before the time limit" in entry
        for entry in session.logs
    )


# --- _session() connection handling --------------------------------------
#
# taskbridge.py:557-646 never ran under coverage: the per-connection
# handler — the first message must be a task, a handler error still sends
# `done` when a summary exists and `error` otherwise, a clean answer
# reaches the evaluator as `done`, and a cancel stops the handler with
# "(stopped: time is up)". A fake websocket stands in for the evaluator.


class _SessionWs(_RecordingWs):
    """A websocket stand-in for _session(): one first message, then frames."""

    def __init__(self, first, frames=()):
        super().__init__()
        self._first = first
        self._taken = False
        self._frames = list(frames)

    async def recv(self):
        if not self._taken:
            self._taken = True
            if isinstance(self._first, Exception):
                raise self._first
            return self._first
        raise taskbridge.ConnectionClosed(None, None)

    def __aiter__(self):
        return self._iter()

    async def _iter(self):
        for delay, frame in self._frames:
            await asyncio.sleep(delay)
            yield frame
        await asyncio.sleep(3600)
        yield  # pragma: no cover - the reader is cancelled first


def _task_message():
    return json.dumps(
        {"type": "task", "instruction": "do it", "workdir": "/app"}
    )


def test_session_handler_answer_reaches_evaluator_as_done():
    ws = _SessionWs(_task_message())

    async def handler(session):
        return "final answer"

    _run(taskbridge._session(ws, handler))
    assert [json.loads(f) for f in ws.sent] == [
        {"type": "done", "final_message": "final answer"}
    ]


def test_session_rejects_first_message_that_is_not_json():
    ws = _SessionWs("not json at all")

    async def handler(session):  # pragma: no cover - never reached
        return "nope"

    _run(taskbridge._session(ws, handler))
    assert [json.loads(f) for f in ws.sent] == [
        {"type": "error", "message": "expected a task message first"}
    ]


def test_session_rejects_first_message_that_is_not_a_task():
    ws = _SessionWs(json.dumps({"type": "hello", "instruction": "do it"}))

    async def handler(session):  # pragma: no cover - never reached
        return "nope"

    _run(taskbridge._session(ws, handler))
    assert [json.loads(f) for f in ws.sent] == [
        {"type": "error", "message": "expected a task message first"}
    ]


def test_session_returns_immediately_when_socket_closes_first():
    ws = _SessionWs(taskbridge.ConnectionClosed(None, None))

    async def handler(session):  # pragma: no cover - never reached
        return "nope"

    _run(taskbridge._session(ws, handler))
    assert ws.sent == []


def test_session_handler_error_with_summary_still_sends_done(capsys):
    ws = _SessionWs(_task_message())

    async def handler(session):
        session.final_message = "partial summary"
        raise RuntimeError("boom")

    _run(taskbridge._session(ws, handler))
    sent = [json.loads(f) for f in ws.sent]
    assert sent[0]["type"] == "log"
    assert sent[0]["text"].startswith(
        "harness error after its summary: RuntimeError: boom"
    )
    assert sent[1] == {"type": "done", "final_message": "partial summary"}
    assert "harness error: RuntimeError: boom" in capsys.readouterr().err


def test_session_handler_error_without_summary_sends_error():
    ws = _SessionWs(_task_message())

    async def handler(session):
        raise RuntimeError("boom")

    _run(taskbridge._session(ws, handler))
    assert [json.loads(f) for f in ws.sent] == [
        {"type": "error", "message": "RuntimeError: boom"}
    ]


def test_session_cancel_stops_handler_with_stopped_message():
    # The cancel frame arrives 0.1 s in; the handler would run 30 s, so
    # _session waits 2 s, cancels it, and reports "(stopped: time is up)".
    ws = _SessionWs(
        _task_message(), frames=[(0.1, json.dumps({"type": "cancel"}))]
    )

    async def handler(session):
        await asyncio.sleep(30)
        return "too late"

    _run(taskbridge._session(ws, handler))
    assert [json.loads(f) for f in ws.sent] == [
        {"type": "done", "final_message": "(stopped: time is up)"}
    ]


def test_session_cancel_returns_handler_answer_finished_in_grace_window():
    # taskbridge.py:625->628 never ran under branch coverage: _session()
    # waits 2 s after a cancel, but every cancel test has a handler that
    # outlives the wait, so the work.done() true side — the handler's
    # answer returned instead of "(stopped: time is up)" — has no test.
    # The handler must still be running when the cancel lands (so
    # _session takes the cancel branch), then finish inside the 2 s
    # grace: it waits for the cancel, sleeps 0.5 s, and returns.
    ws = _SessionWs(
        _task_message(), frames=[(0.1, json.dumps({"type": "cancel"}))]
    )

    async def handler(session):
        await session.cancelled.wait()
        await asyncio.sleep(0.5)
        return "late answer"

    _run(taskbridge._session(ws, handler))
    assert [json.loads(f) for f in ws.sent] == [
        {"type": "done", "final_message": "late answer"}
    ]


# --- Residual branches from the closing coverage re-run ------------------
#
# A second coverage pass after the day's items landed showed four more
# untested lines: _read()'s ConnectionClosed pass, exec()'s ok:false
# raise, _session()'s ConnectionClosed pass on the final send, and
# lines()' mid-stream oversize handling. Each is one small test.


class _ClosingWs(_RecordingWs):
    """A websocket whose iterator reports a clean close."""

    def __aiter__(self):
        return self._iter()

    async def _iter(self):
        raise taskbridge.ConnectionClosed(None, None)
        yield  # pragma: no cover - makes this an async generator


def test_session_read_clean_close_is_silent(capsys):
    # taskbridge.py:164 never ran: a ConnectionClosed from the iterator
    # ends _read() without logging — only the waiters are released.
    async def drive():
        ws = _ClosingWs()
        session = taskbridge.Session(ws, {"instruction": "do it"})
        future = asyncio.get_running_loop().create_future()
        session._waiting["1"] = future
        await session._read()
        return future, session

    future, session = _run(drive())
    assert session.cancelled.is_set()
    assert future.done()
    with pytest.raises(taskbridge.Cancelled):
        future.result()
    assert capsys.readouterr().err == ""


def test_session_exec_error_result_raises():
    # taskbridge.py:242 never ran: an evaluator result with ok:false
    # becomes a TaskError naming the reported error.
    session = _StubSession()
    session.result = {"ok": False, "error": "container refused"}
    with pytest.raises(TaskError, match="container refused"):
        _run(session.exec("ls"))


class _SendClosingWs(_SessionWs):
    """A websocket that drops the connection on the final send."""

    async def send(self, frame: str) -> None:
        raise taskbridge.ConnectionClosed(None, None)


def test_session_done_send_close_is_swallowed():
    # taskbridge.py:642-643 never ran: if the socket closes while the
    # `done` frame is being sent, _session() ends quietly.
    ws = _SendClosingWs(_task_message())

    async def handler(session):
        return "final answer"

    _run(taskbridge._session(ws, handler))  # must not raise
    assert ws.sent == []


async def _collect_lines_slow(chunks, max_line=taskbridge.MAX_LINE):
    # Feeds chunks with a pause between them, so lines() reads each chunk
    # before the next arrives — the only way a newline-free run grows
    # past max_line inside one read() call.
    reader = asyncio.StreamReader()

    async def feed():
        for chunk in chunks:
            reader.feed_data(chunk)
            await asyncio.sleep(0.2)
        reader.feed_eof()

    feeder = asyncio.create_task(feed())
    out = [line async for line in taskbridge.lines(reader, max_line)]
    await feeder
    return out


def test_lines_clears_oversized_buffer_mid_stream():
    # taskbridge.py:1373-1374 never ran: a run of bytes with no newline
    # that grows past max_line is dropped whole, and the next line after
    # the newline is still yielded.
    assert _run(
        _collect_lines_slow([b"x" * 10, b"\nshort\n"], max_line=5)
    ) == [b"short"]
