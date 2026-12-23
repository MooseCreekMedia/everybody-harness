"""Offline unit tests for the scripted solver in examples/scripted_solve.py.

The solver is the harness side of the walkthrough: a fixed script that
counts lines, words, and unique words in `input.txt` and writes the
counts to `output.txt`. The end-to-end run in CI only ever exercises the
happy path against the real fixture, so these tests pin down the
counting against a fake session — including other inputs, so the counts
are proven computed rather than hardcoded — plus the boot test for the
`__main__` entry point. Run with:

    python -m pytest tests/ -q

The solver reads nothing from the environment at import time, so no
dummy credentials are needed for these tests.
"""

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..", "examples")
)

import scripted_solve


class FakeSession:
    """Records the solver's session calls and serves canned answers."""

    def __init__(self, text):
        self.text = text
        self.calls = []
        self.written = {}
        self.final_message = None

    async def log(self, message):
        self.calls.append(("log", message))

    async def exec(self, command):
        self.calls.append(("exec", command))
        if command == "pwd && ls":
            return {"output": "sandbox\ninput.txt\n"}
        if command == "cat output.txt":
            return {"output": self.written["output.txt"]}
        raise AssertionError(f"unexpected exec: {command!r}")

    async def read_file(self, path):
        self.calls.append(("read_file", path))
        assert path == "input.txt"
        return self.text.encode("utf-8")

    async def write_file(self, path, data):
        self.calls.append(("write_file", path, data))
        assert path == "output.txt"
        self.written[path] = data
        return len(data.encode("utf-8"))


def _expected_report(text):
    lines = len(text.splitlines())
    words = text.split()
    return (
        f"lines: {lines}\n"
        f"words: {len(words)}\n"
        f"unique: {len(set(words))}\n"
    )


def _run_solve(text):
    session = FakeSession(text)
    final = asyncio.run(scripted_solve.solve(session))
    return session, final


def test_solve_counts_the_real_fixture():
    fixture = (
        Path(__file__).resolve().parent.parent
        / "examples" / "fixture" / "input.txt"
    ).read_text(encoding="utf-8")
    report = _expected_report(fixture)
    assert report == "lines: 3\nwords: 15\nunique: 10\n"
    session, final = _run_solve(fixture)
    assert session.written["output.txt"] == report
    assert final == (
        "Read input.txt and wrote output.txt (30 bytes), verified by "
        f"reading it back:\n{report}"
    )
    assert session.final_message == final


def test_solve_counts_a_different_input():
    # A second input proves the counts are computed, not hardcoded to
    # the fixture's 3 / 15 / 10.
    text = "one two\ntwo three three\n"
    report = _expected_report(text)
    assert report == "lines: 2\nwords: 5\nunique: 3\n"
    session, final = _run_solve(text)
    assert session.written["output.txt"] == report
    assert "wrote output.txt (28 bytes)" in final
    assert session.final_message == final


def test_solve_counts_input_without_a_trailing_newline():
    text = "a b c"
    report = _expected_report(text)
    assert report == "lines: 1\nwords: 3\nunique: 3\n"
    session, final = _run_solve(text)
    assert session.written["output.txt"] == report
    assert "wrote output.txt (28 bytes)" in final


def test_solve_calls_in_script_order():
    session, _ = _run_solve("x y\n")
    kinds = [call[0] for call in session.calls]
    assert kinds == [
        "log", "exec", "log", "read_file", "write_file", "exec",
    ]
    assert session.calls[1] == ("exec", "pwd && ls")
    assert session.calls[3] == ("read_file", "input.txt")
    assert session.calls[5] == ("exec", "cat output.txt")


# --- __main__: the scripted entry point boots ------------------------------
#
# scripted_solve.py's only uncovered line is the `if __name__ ==
# "__main__"` block: it starts the real server, so no unit test can
# reach it. This test runs `python examples/scripted_solve.py` as a
# subprocess, waits for the listening line, then terminates it —
# proving the entry point boots.


def test_main_entry_point_starts_listening():
    import select
    import signal
    import socket
    import subprocess

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = {**os.environ, "PORT": str(port)}
    proc = subprocess.Popen(
        [
            sys.executable,
            str(
                Path(__file__).resolve().parent.parent
                / "examples" / "scripted_solve.py"
            ),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    try:
        ready, _, _ = select.select([proc.stdout], [], [], 10)
        assert ready, "scripted_solve.py printed nothing within 10 s"
        assert proc.stdout.readline().strip() == f"listening on {port}"
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    assert proc.returncode == -signal.SIGTERM
