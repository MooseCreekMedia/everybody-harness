"""A scripted solver for the example walkthrough: no model, no API key.

`serve.py` drives a model through the task. This file shows the other
half of the harness — the `taskbridge.Session` API — with a fixed script
instead, so the protocol can be run end to end for free:

    python examples/scripted_solve.py        # serves on $PORT (default 8765)

Then submit the example task with the client in this directory:

    python examples/taskbridge_client.py

The script performs exactly the steps the example task's instruction
describes: read `input.txt` from the task container, count its lines,
words, and unique words, write the counts to `output.txt`, and read the
result back with `exec` before reporting it as the final message.
"""

import os
import sys

# Allow running from anywhere: the harness modules live in the repo root.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import taskbridge  # noqa: E402


async def solve(session: taskbridge.Session) -> str:
  """Counts lines/words/unique words in `input.txt`; writes `output.txt`.

  Args:
    session: The task session handed to the solver by `taskbridge`.

  Returns:
    The final message describing what was written.
  """
  await session.log("scripted solver: inspecting the working directory")
  listing = await session.exec("pwd && ls")
  await session.log(f"working directory listing:\n{listing['output']}")

  text = (await session.read_file("input.txt")).decode("utf-8")
  words = text.split()
  report = (
      f"lines: {len(text.splitlines())}\n"
      f"words: {len(words)}\n"
      f"unique: {len(set(words))}\n"
  )

  size = await session.write_file("output.txt", report)
  check = await session.exec("cat output.txt")
  final = (
      f"Read input.txt and wrote output.txt ({size} bytes), verified by "
      f"reading it back:\n{check['output']}"
  )
  # Keep the latest summary on the session too: taskbridge sends it if
  # the task is cancelled before solve() returns.
  session.final_message = final
  return final


if __name__ == "__main__":
  taskbridge.run(solve)
