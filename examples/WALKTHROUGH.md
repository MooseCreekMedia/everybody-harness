# Walkthrough: the taskbridge protocol, end to end, with no model

The harness normally runs under an evaluator, which connects over the
taskbridge protocol, hands the harness a task, and runs the harness's
tool requests inside a task container. This walkthrough replaces both
sides with small scripts from this directory, so the whole exchange can
be run and read locally — no evaluator, no model, no API key, no cost:

- `scripted_solve.py` is the harness side: a solver with a fixed script
  instead of a model. It uses the same `taskbridge.Session` API
  (`exec`, `read_file`, `write_file`, `log`) that `serve.py` uses.
- `taskbridge_client.py` is the evaluator side: a minimal client that
  connects, submits one trivial task, and answers the solver's requests
  against a local sandbox directory — the container you control. It
  prints every frame.
- `fixture/input.txt` is the task's input: three lines of harmless text.

The task: read `input.txt`, count its lines, words, and unique words,
and write the counts to `output.txt`. When the run finishes, the client
recomputes the counts from the fixture and checks the file the solver
wrote against them.

## Prerequisites

- Python 3.11 or newer. The client bounds the run with
  `asyncio.timeout`, which was added in 3.11; on 3.10 it fails
  before sending anything.
- The repo's pinned dependencies (the walkthrough itself needs only
  `websockets`, but install the repo set):

  ```bash
  python3 -m venv .venv && source .venv/bin/activate
  pip install -r requirements.txt
  ```

## Run it

From the repo root, in two terminals:

```bash
# terminal 1 — start the harness (listens on port 8765; PORT overrides)
python examples/scripted_solve.py

# terminal 2 — submit the task
python examples/taskbridge_client.py
```

The client recreates `examples/sandbox/` (git-ignored), plants the
fixture there as `input.txt`, and sends the task. Options:
`--url ws://127.0.0.1:PORT` for a server on another port,
`--sandbox DIR` for a different working directory.

## Expected output

The client exits 0 and ends with:

```text
<-- done. final message:
Read input.txt and wrote output.txt (30 bytes), verified by reading it back:
lines: 3
words: 15
unique: 10

client: output.txt matches the counts computed from the fixture
```

and `examples/sandbox/output.txt` contains:

```text
lines: 3
words: 15
unique: 10
```

A full saved transcript of a real run — every protocol frame, in order —
is in [`example-run.txt`](example-run.txt). (Paths in it are the machine
that produced it; yours will differ.)

## What this proves, and what it does not

It proves the serve protocol works end to end outside an evaluator: a
task goes in over the WebSocket, the solver's `exec` / `read_file` /
`write_file` requests come back and are served, and a `done` frame
carries the final message — with the produced file checked against an
independent recomputation, not just eyeballed.

It does not run a model, and the sandbox is a plain local directory, not
the evaluator's container: nothing here grades a task or reproduces
PLEBench scoring. To run a real model against your own client, keep the
client and point terminal 1 at `python serve.py` with a model configured
as in [`local-run.md`](local-run.md).

One caution: a solver's `exec` requests run as shell commands in the
sandbox, on your machine. The client confines `read_file` / `write_file`
to the sandbox, but `exec` is a shell — only submit tasks to solvers you
trust, as with the harness itself (see [`../SECURITY.md`](../SECURITY.md)).
