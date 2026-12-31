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
import json
import os
import socket
import subprocess
import sys

import pytest
from websockets.asyncio.server import serve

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


# --- Sandbox._inside() -------------------------------------------------


def test_inside_resolves_a_plain_path(tmp_path):
  box = Sandbox(tmp_path)
  assert box._inside("input.txt") == tmp_path / "input.txt"


def test_inside_resolves_a_nested_path(tmp_path):
  box = Sandbox(tmp_path)
  assert box._inside("sub/dir/out.txt") == tmp_path / "sub" / "dir" / "out.txt"


def test_inside_allows_the_root_itself(tmp_path):
  box = Sandbox(tmp_path)
  assert box._inside(".") == tmp_path


def test_inside_refuses_a_parent_escape(tmp_path):
  box = Sandbox(tmp_path)
  with pytest.raises(ValueError, match="escapes the sandbox"):
    box._inside("../escape.txt")


def test_inside_refuses_a_nested_parent_escape(tmp_path):
  box = Sandbox(tmp_path)
  with pytest.raises(ValueError, match="escapes the sandbox"):
    box._inside("sub/../../escape.txt")


def test_inside_refuses_an_absolute_path_outside(tmp_path):
  box = Sandbox(tmp_path)
  with pytest.raises(ValueError, match="escapes the sandbox"):
    box._inside("/etc/passwd")


# --- Sandbox.read_file() / write_file() ---------------------------------


def test_read_file_round_trips_bytes(tmp_path):
  box = Sandbox(tmp_path)
  (tmp_path / "input.txt").write_bytes(b"hello\x00world")

  async def main():
    result = await box.read_file({"path": "input.txt"})
    assert result == {
        "ok": True,
        "size": 11,
        "truncated": False,
        "content_b64": base64.b64encode(b"hello\x00world").decode(),
    }

  asyncio.run(main())


def test_read_file_reports_truncation_over_the_limit(tmp_path, monkeypatch):
  box = Sandbox(tmp_path)
  (tmp_path / "big.txt").write_bytes(b"0123456789")
  monkeypatch.setattr(taskbridge_client, "MAX_READ_BYTES", 3)

  async def main():
    result = await box.read_file({"path": "big.txt"})
    assert result == {
        "ok": True,
        "size": 10,
        "truncated": True,
        "content_b64": "",
    }

  asyncio.run(main())


def test_read_file_missing_file_raises(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    with pytest.raises(FileNotFoundError):
      await box.read_file({"path": "nope.txt"})

  asyncio.run(main())


def test_write_file_creates_and_reports_size(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    result = await box.write_file({
        "path": "out.txt",
        "content_b64": base64.b64encode(b"abc").decode(),
    })
    assert result == {"ok": True, "size": 3}
    assert (tmp_path / "out.txt").read_bytes() == b"abc"

  asyncio.run(main())


def test_write_file_creates_parent_directories(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    await box.write_file({
        "path": "sub/dir/out.txt",
        "content_b64": base64.b64encode(b"x").decode(),
    })
    assert (tmp_path / "sub" / "dir" / "out.txt").read_bytes() == b"x"

  asyncio.run(main())


def test_write_file_appends_when_asked(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    await box.write_file({
        "path": "out.txt",
        "content_b64": base64.b64encode(b"ab").decode(),
    })
    result = await box.write_file({
        "path": "out.txt",
        "content_b64": base64.b64encode(b"cd").decode(),
        "append": True,
    })
    assert result == {"ok": True, "size": 4}
    assert (tmp_path / "out.txt").read_bytes() == b"abcd"

  asyncio.run(main())


def test_write_file_overwrites_by_default(tmp_path):
  box = Sandbox(tmp_path)
  (tmp_path / "out.txt").write_bytes(b"longer old content")

  async def main():
    await box.write_file({
        "path": "out.txt",
        "content_b64": base64.b64encode(b"new").decode(),
    })
    assert (tmp_path / "out.txt").read_bytes() == b"new"

  asyncio.run(main())


# --- Sandbox.exec() ----------------------------------------------------


def test_exec_returns_exit_code_and_output(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    result = await box.exec({"command": "echo hi", "timeout_sec": 10})
    assert result == {
        "ok": True,
        "exit_code": 0,
        "output": "hi\n",
        "truncated": False,
        "timed_out": False,
    }

  asyncio.run(main())


def test_exec_reports_a_nonzero_exit(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    result = await box.exec({"command": "exit 3", "timeout_sec": 10})
    assert result["ok"] is True
    assert result["exit_code"] == 3
    assert result["timed_out"] is False

  asyncio.run(main())


def test_exec_merges_stderr_into_output(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    result = await box.exec(
        {"command": "echo out; echo err >&2", "timeout_sec": 10}
    )
    assert result["output"] == "out\nerr\n"

  asyncio.run(main())


def test_exec_kills_a_command_past_its_timeout(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    result = await box.exec({"command": "sleep 5", "timeout_sec": 1})
    assert result["timed_out"] is True
    assert result["exit_code"] != 0

  asyncio.run(main())


def test_exec_zero_timeout_means_the_default(tmp_path):
  # timeout_sec 0 falls back to 120, so a 2-second command still finishes.
  box = Sandbox(tmp_path)

  async def main():
    result = await box.exec({"command": "sleep 2", "timeout_sec": 0})
    assert result["timed_out"] is False
    assert result["exit_code"] == 0

  asyncio.run(main())


def test_exec_truncates_long_output(tmp_path, monkeypatch):
  box = Sandbox(tmp_path)
  monkeypatch.setattr(taskbridge_client, "MAX_OUTPUT_CHARS", 5)

  async def main():
    result = await box.exec({"command": "echo 0123456789", "timeout_sec": 10})
    assert result["output"] == "01234"
    assert result["truncated"] is True

  asyncio.run(main())


def test_exec_without_a_command_raises(tmp_path):
  box = Sandbox(tmp_path)

  async def main():
    with pytest.raises(KeyError):
      await box.exec({"timeout_sec": 10})

  asyncio.run(main())


# --- run() exits -------------------------------------------------------
#
# These tests pin down run()'s exits over a stub server that answers the
# task instead of a real solver: the success exit (0) and the ways it
# returns 1.


def _free_port() -> int:
  with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    return sock.getsockname()[1]


async def _run_against(handler, sandbox_root):
  port = _free_port()
  async with serve(handler, "127.0.0.1", port):
    return await taskbridge_client.run(
        f"ws://127.0.0.1:{port}", sandbox_root
    )


def test_run_returns_0_when_output_txt_matches(tmp_path):
  # The solver side is faked: the stub writes output.txt itself with the
  # counts recomputed from the fixture independently of expected_report(),
  # then sends done. run() must accept the run with 0.
  fixture = (
      os.path.join(
          os.path.dirname(__file__), "..", "examples", "fixture", "input.txt"
      )
  )
  with open(fixture, encoding="utf-8") as fh:
    text = fh.read()
  words = text.split()
  report = (
      f"lines: {len(text.splitlines())}\n"
      f"words: {len(words)}\n"
      f"unique: {len(set(words))}\n"
  )

  async def handler(ws):
    await ws.recv()  # the task
    await ws.send(json.dumps({
        "type": "write_file", "id": 3, "path": "output.txt",
        "content_b64": base64.b64encode(report.encode()).decode(),
    }))
    result = json.loads(await ws.recv())
    assert result["ok"] is True
    await ws.send(
        json.dumps({"type": "done", "final_message": "counts written"})
    )

  async def main():
    assert await _run_against(handler, tmp_path / "sandbox") == 0

  asyncio.run(main())


def test_run_returns_1_on_an_error_frame(tmp_path):
  async def handler(ws):
    await ws.recv()  # the task
    await ws.send(json.dumps({"type": "error", "message": "boom"}))

  async def main():
    assert await _run_against(handler, tmp_path / "sandbox") == 1

  asyncio.run(main())


def test_run_ignores_an_unknown_frame_kind(tmp_path, capsys):
  # examples/taskbridge_client.py:177->163 never ran under branch
  # coverage: run()'s dispatch has no else, so an unrecognized type
  # falls through to the next frame, but no test sends one before done.
  async def handler(ws):
    await ws.recv()  # the task
    await ws.send(json.dumps({"type": "ping"}))
    await ws.send(json.dumps({"type": "log", "text": "still here"}))
    await ws.send(
        json.dumps({"type": "done", "final_message": "wrote nothing"})
    )

  async def main():
    # 1: no output.txt was written; the point is the run reached done
    # instead of choking on the ping.
    assert await _run_against(handler, tmp_path / "sandbox") == 1

  asyncio.run(main())
  assert "<-- log: still here" in capsys.readouterr().out


def test_run_returns_1_when_the_server_closes_without_done(tmp_path):
  async def handler(ws):
    await ws.recv()  # the task; then close without a done frame

  async def main():
    assert await _run_against(handler, tmp_path / "sandbox") == 1

  asyncio.run(main())


def test_run_reports_a_failing_sandbox_call_instead_of_crashing(tmp_path):  # A read_file for a missing file must reach the harness as ok: false
  # (the client's docstring: errors are "reported to the harness, not
  # hidden"), not kill the client.
  seen = {}

  async def handler(ws):
    await ws.recv()  # the task
    await ws.send(json.dumps(
        {"type": "read_file", "id": 7, "path": "nope.txt"}
    ))
    seen["result"] = json.loads(await ws.recv())
    # Then close without done, so run() ends with 1.

  async def main():
    assert await _run_against(handler, tmp_path / "sandbox") == 1
    result = seen["result"]
    assert result["type"] == "result"
    assert result["id"] == 7
    assert result["ok"] is False
    assert "FileNotFoundError" in result["error"]

  asyncio.run(main())


def test_run_prints_log_and_usage_frames_and_continues(tmp_path, capsys):
  # Log and usage frames are informational: the client prints them and
  # keeps waiting for the done frame.
  async def handler(ws):
    await ws.recv()  # the task
    await ws.send(json.dumps({"type": "log", "text": "working..."}))
    await ws.send(json.dumps(
        {"type": "usage", "input_tokens": 10, "output_tokens": 5}
    ))
    await ws.send(
        json.dumps({"type": "done", "final_message": "wrote nothing"})
    )

  async def main():
    assert await _run_against(handler, tmp_path / "sandbox") == 1

  asyncio.run(main())
  out = capsys.readouterr().out
  assert "<-- log: working..." in out
  assert '"input_tokens": 10' in out


def test_run_returns_1_when_the_harness_goes_quiet(tmp_path, monkeypatch, capsys):
  # The 150-second task budget is the client's own timeout: shorten only
  # that one call (websockets uses asyncio.timeout internally with other
  # values, which pass through unchanged) and a server that never answers
  # must end the run with 1 instead of hanging.
  real_timeout = asyncio.timeout

  def fast_timeout(seconds):
    return real_timeout(0.05 if seconds == 150 else seconds)

  monkeypatch.setattr(asyncio, "timeout", fast_timeout)

  async def handler(ws):
    await ws.recv()  # the task; then answer nothing
    await asyncio.sleep(1)

  async def main():
    assert await _run_against(handler, tmp_path / "sandbox") == 1

  asyncio.run(main())
  assert "timed out waiting for the harness" in capsys.readouterr().out


def test_run_returns_1_when_output_txt_is_missing(tmp_path):
  async def handler(ws):
    await ws.recv()  # the task
    await ws.send(
        json.dumps({"type": "done", "final_message": "wrote nothing"})
    )

  async def main():
    assert await _run_against(handler, tmp_path / "sandbox") == 1

  asyncio.run(main())


def test_run_recreates_a_sandbox_that_already_exists(tmp_path):
  # run() wipes the sandbox before planting input.txt, so a stale
  # output.txt from an earlier run cannot pass the check by accident.
  sandbox = tmp_path / "sandbox"
  sandbox.mkdir()
  (sandbox / "output.txt").write_text("stale counts\n")

  async def handler(ws):
    await ws.recv()  # the task
    await ws.send(
        json.dumps({"type": "done", "final_message": "wrote nothing"})
    )

  async def main():
    assert await _run_against(handler, sandbox) == 1
    assert not (sandbox / "output.txt").exists()
    assert (sandbox / "input.txt").exists()

  asyncio.run(main())


# --- main() entry point ------------------------------------------------


def test_client_help_exits_zero():
  # The argparse wiring in main() is otherwise untested; --help proves
  # the entry point runs and documents its --url / --sandbox options.
  client = os.path.join(
      os.path.dirname(__file__), "..", "examples", "taskbridge_client.py"
  )
  result = subprocess.run(
      [sys.executable, client, "--help"], capture_output=True, text=True
  )
  assert result.returncode == 0
  assert "--url" in result.stdout
  assert "--sandbox" in result.stdout


def test_main_passes_parsed_args_to_run(monkeypatch, tmp_path):
  # main() parses --url / --sandbox and exits with run()'s status; patch
  # run() so no server is needed.
  seen = {}

  async def fake_run(url, sandbox_root):
    seen["url"] = url
    seen["sandbox"] = sandbox_root
    return 0

  monkeypatch.setattr(taskbridge_client, "run", fake_run)
  monkeypatch.setattr(sys, "argv", [
      "taskbridge_client.py",
      "--url", "ws://127.0.0.1:9999",
      "--sandbox", str(tmp_path / "box"),
  ])
  with pytest.raises(SystemExit) as exc:
    taskbridge_client.main()
  assert exc.value.code == 0
  assert seen["url"] == "ws://127.0.0.1:9999"
  assert seen["sandbox"] == tmp_path / "box"


def test_main_exits_with_run_failure_status(monkeypatch):
  async def fake_run(url, sandbox_root):
    return 1

  monkeypatch.setattr(taskbridge_client, "run", fake_run)
  monkeypatch.setattr(sys, "argv", ["taskbridge_client.py"])
  with pytest.raises(SystemExit) as exc:
    taskbridge_client.main()
  assert exc.value.code == 1


# --- _short() ----------------------------------------------------------


def test_short_keeps_short_text():
  assert _short("hello") == "hello"


def test_short_keeps_text_exactly_at_the_limit():
  assert _short("x" * 400) == "x" * 400


def test_short_truncates_over_the_limit_with_marker():
  assert _short("x" * 401) == "x" * 400 + " [...]"


def test_short_honours_a_custom_limit():
  assert _short("abcdef", limit=3) == "abc [...]"
