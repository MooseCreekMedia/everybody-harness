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

import json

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
