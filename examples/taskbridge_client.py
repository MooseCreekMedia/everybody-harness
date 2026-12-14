"""A minimal taskbridge client: submit one task to a running harness.

An evaluator normally plays this role. This client is just enough of one
to try the protocol without it: it connects to a harness server, sends a
single task, and answers the harness's `exec` / `read_file` / `write_file`
requests against a local sandbox directory — the container you control.
Every frame is printed, so the whole exchange can be followed.

    # terminal 1: a harness to talk to (the scripted solver needs no model)
    python examples/scripted_solve.py

    # terminal 2: this client
    python examples/taskbridge_client.py

The client plants `fixture/input.txt` in a fresh sandbox, sends the task
below, and afterwards checks that the `output.txt` the solver wrote
matches the counts it computes from the fixture itself. Exit status is 0
when the run completes and the check passes, 1 otherwise.

Only run solvers you trust against this client: a solver's `exec`
requests run as shell commands in the sandbox, on your machine.
`read_file` / `write_file` requests are confined to the sandbox.
"""

import argparse
import asyncio
import base64
import json
from pathlib import Path
import shutil
import sys

from websockets.asyncio.client import connect

MAX_FRAME = 16 << 20  # the protocol's per-message limit (taskbridge.py)
MAX_READ_BYTES = 10_000_000  # the protocol's single-read limit
MAX_OUTPUT_CHARS = 1_000_000  # this client's cap on one exec result

INSTRUCTION = (
    "Read input.txt in the working directory. Count its lines, words, "
    "and unique words, and write the counts to output.txt, one per line, "
    "as 'lines: N', 'words: N', and 'unique: N'. Then report what you "
    "wrote."
)

HERE = Path(__file__).resolve().parent


def expected_report(fixture_text: str) -> str:
  """Returns the `output.txt` the task asks for, computed from the fixture."""
  words = fixture_text.split()
  return (
      f"lines: {len(fixture_text.splitlines())}\n"
      f"words: {len(words)}\n"
      f"unique: {len(set(words))}\n"
  )


class Sandbox:
  """Answers harness requests against one local directory."""

  def __init__(self, root: Path):
    self.root = root

  def _inside(self, path: str) -> Path:
    """Resolves `path` inside the sandbox; refuses anything outside it."""
    target = (self.root / path).resolve()
    if target != self.root and self.root not in target.parents:
      raise ValueError(f"path escapes the sandbox: {path}")
    return target

  async def exec(self, msg: dict) -> dict:
    timeout = min(max(int(msg.get("timeout_sec") or 120), 1), 600)
    proc = await asyncio.create_subprocess_exec(
        "bash", "-c", msg["command"],
        cwd=self.root,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    timed_out = False
    try:
      out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
      timed_out = True
      proc.kill()
      out, _ = await proc.communicate()
    text = out.decode("utf-8", "replace")
    return {
        "ok": True,
        "exit_code": proc.returncode,
        "output": text[:MAX_OUTPUT_CHARS],
        "truncated": len(text) > MAX_OUTPUT_CHARS,
        "timed_out": timed_out,
    }

  async def read_file(self, msg: dict) -> dict:
    target = self._inside(msg["path"])
    data = target.read_bytes()
    if len(data) > MAX_READ_BYTES:
      # taskbridge raises on a truncated read; report it the same way.
      return {"ok": True, "size": len(data), "truncated": True,
              "content_b64": ""}
    return {
        "ok": True,
        "size": len(data),
        "truncated": False,
        "content_b64": base64.b64encode(data).decode(),
    }

  async def write_file(self, msg: dict) -> dict:
    target = self._inside(msg["path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    data = base64.b64decode(msg["content_b64"])
    with open(target, "ab" if msg.get("append") else "wb") as f:
      f.write(data)
    return {"ok": True, "size": target.stat().st_size}


def _short(text: str, limit: int = 400) -> str:
  return text if len(text) <= limit else text[:limit] + " [...]"


async def run(url: str, sandbox_root: Path) -> int:
  fixture_text = (HERE / "fixture" / "input.txt").read_text()
  if sandbox_root.exists():
    shutil.rmtree(sandbox_root)
  sandbox_root.mkdir(parents=True)
  (sandbox_root / "input.txt").write_text(fixture_text)
  sandbox = Sandbox(sandbox_root)

  task = {
      "type": "task",
      "instruction": INSTRUCTION,
      "workdir": str(sandbox_root),
      "limits": {"agent_timeout_sec": 120},
  }
  final_message = None
  async with connect(url, max_size=MAX_FRAME) as ws:
    send_lock = asyncio.Lock()

    async def send(message: dict) -> None:
      async with send_lock:
        await ws.send(json.dumps(message))

    async def handle(msg: dict) -> None:
      kind = msg["type"]
      handler = {
          "exec": sandbox.exec,
          "read_file": sandbox.read_file,
          "write_file": sandbox.write_file,
      }[kind]
      try:
        result = await handler(msg)
      except Exception as exc:  # reported to the harness, not hidden
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
      await send({"type": "result", "id": msg["id"], **result})
      print(f"--> result #{msg['id']}: {_short(json.dumps(result))}")

    print(f"--> task: {INSTRUCTION}")
    await send(task)
    try:
      async with asyncio.timeout(150):  # the task budget, plus grace
        async for frame in ws:
          msg = json.loads(frame)
          kind = msg.get("type")
          if kind in ("exec", "read_file", "write_file"):
            detail = msg.get("command") or msg.get("path") or ""
            print(f"<-- {kind} #{msg['id']}: {_short(detail)}")
            asyncio.create_task(handle(msg))
          elif kind == "log":
            print(f"<-- log: {msg['text']}")
          elif kind == "usage":
            print(f"<-- usage: {json.dumps(msg)}")
          elif kind == "done":
            final_message = msg["final_message"]
            break
          elif kind == "error":
            print(f"<-- error: {msg['message']}")
            return 1
    except TimeoutError:
      print("client: timed out waiting for the harness")
      return 1

  if final_message is None:
    print("client: the connection closed without a final message")
    return 1
  print(f"<-- done. final message:\n{final_message}")

  written = sandbox_root / "output.txt"
  if written.exists() and written.read_text() == expected_report(fixture_text):
    print("client: output.txt matches the counts computed from the fixture")
    return 0
  print("client: output.txt is missing or does not match the fixture counts")
  return 1


def main() -> None:
  parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  parser.add_argument(
      "--url", default="ws://127.0.0.1:8765",
      help="the harness server's WebSocket URL (default: %(default)s)")
  parser.add_argument(
      "--sandbox", type=Path, default=HERE / "sandbox",
      help="directory the task runs in; recreated each run "
           "(default: %(default)s)")
  args = parser.parse_args()
  sys.exit(asyncio.run(run(args.url, args.sandbox)))


if __name__ == "__main__":
  main()
