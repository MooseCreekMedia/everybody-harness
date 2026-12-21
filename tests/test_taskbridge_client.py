"""Offline unit tests for the example client in examples/taskbridge_client.py.

The client is the evaluator side of the walkthrough: it answers the
solver's `exec` / `read_file` / `write_file` requests against a local
sandbox directory and checks the solver's output against an independent
recomputation. The end-to-end run in CI only ever exercises the happy
path, so these tests pin down the pieces a wrong value can reach
first: the count recomputation (`expected_report`), frame truncation
(`_short`), sandbox confinement (`Sandbox._inside`), the file helpers,
the shell helper, and `run()`'s failure exits. Run with:

    python -m pytest tests/ -q

The client reads nothing from the environment at import time, so no
dummy credentials are needed for these tests.
"""

import asyncio
import base64
import os
import sys

import pytest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..", "examples")
)

import taskbridge_client
from taskbridge_client import Sandbox, _short, expected_report


# --- expected_report() -------------------------------------------------


def test_expected_report_fixture_counts():
  text = (
      "the quick brown fox\n"
      "jumps over the lazy dog\n"
      "the dog barks at the fox\n"
  )
  assert expected_report(text) == (
      "lines: 3\nwords: 15\nunique: 10\n"
  )


def test_expected_report_empty_text():
  assert expected_report("") == "lines: 0\nwords: 0\nunique: 0\n"


def test_expected_report_repeated_words_and_no_trailing_newline():
  assert expected_report("foo bar\nfoo") == (
      "lines: 2\nwords: 3\nunique: 2\n"
  )


def test_expected_report_matches_the_shipped_fixture():
  fixture = (
      os.path.join(
          os.path.dirname(__file__), "..", "examples", "fixture", "input.txt"
      )
  )
  with open(fixture, encoding="utf-8") as fh:
    assert expected_report(fh.read()) == (
        "lines: 3\nwords: 15\nunique: 10\n"
    )


# --- _short() ----------------------------------------------------------


def test_short_keeps_short_text():
  assert _short("hello") == "hello"


def test_short_keeps_text_exactly_at_the_limit():
  assert _short("x" * 400) == "x" * 400


def test_short_truncates_over_the_limit_with_marker():
  assert _short("x" * 401) == "x" * 400 + " [...]"


def test_short_honours_a_custom_limit():
  assert _short("abcdef", limit=3) == "abc [...]"
