# everybody-harness

[![Release](https://img.shields.io/github/v/release/MooseCreekMedia/everybody-harness)](https://github.com/MooseCreekMedia/everybody-harness/releases)
[![smoke](https://github.com/MooseCreekMedia/everybody-harness/actions/workflows/smoke.yml/badge.svg)](https://github.com/MooseCreekMedia/everybody-harness/actions/workflows/smoke.yml)

**A minimal agent harness for model evaluation.** It runs a model against a task inside a container: the model gets the task and three tools — `bash`, `read_file`, and `write_file` — and keeps working until it replies without calling a tool. That reply is the result.

This is the harness we use in our own evaluation work: a small agent loop (472 lines in `serve.py`) on a self-contained serve protocol (`taskbridge.py`), with the unglamorous parts handled — deadline wrap-up, retry with backoff, context trimming, and per-call usage reporting. An optional structured run trace (JSON Lines, off by default) can be written next to the task artifacts by setting `HARNESS_TRACE_FILE` — see `CONFIGURATION.md`. CI compiles and imports the modules and the examples, runs the unit tests under coverage with per-file floors (taskbridge.py 100%, serve.py 99%, examples/taskbridge_client.py 99%, examples/scripted_solve.py 90%), and runs the scripted example end to end on every push.

**Status:** research tooling in active use, not a polished library. It works and we rely on it, but it has rough edges and comes with no support.

## Quickstart

Under an evaluator (the normal case), the evaluator sets `OPENAI_BASE_URL` and `OPENAI_API_KEY` for the chosen model and connects over the taskbridge protocol:

```bash
pip install -r requirements.txt
python serve.py        # serves taskbridge on port 8765 (PORT overrides)
```

`submission.yaml` carries the model declaration and the exact startup command we submit with. The default configuration calls the Google-sponsored `google-cloud/gemini-3.8-flash` model, so it needs no API key.

To run it locally against your own Gemini key instead, see [`examples/local-run.md`](examples/local-run.md).

Configuration knobs and their defaults are documented in [`CONFIGURATION.md`](CONFIGURATION.md).

## How it works

`solve(session)` in `serve.py` implements the entire agent loop:

1. Sends a concise system prompt, the task instruction, and three tools (`bash`, `read_file`, and `write_file`).
2. Executes each tool call inside the task container via `session.exec`, `session.read_file`, or `session.write_file`, and returns the output to the model along with the remaining task time in minutes.
3. When the model responds without calling a tool, that response becomes `final_message`. If a response is empty or truncated at the token limit, the loop nudges the model to continue (up to `MAX_NUDGES = 3` times) and concatenates truncated replies.
4. Four minutes before the task deadline (`WRAP_UP_SEC`), any in-flight model call is cancelled and the model is asked for its final summary with `tool_choice="none"`.
5. Transient API failures (`429`, `5xx`, or dropped connections) are logged and retried with backoff (`RETRY_WAITS`, 5 seconds to 2 minutes, stopping before the wrap-up deadline) without polluting the conversation history. If the endpoint returns a `400` context-length error, the older half of long tool outputs is trimmed to the first 1,000 characters (`CUT_KEEP`) and the call is retried.

Long tool results are also middle-truncated at 20,000 characters (`RESULT_CHARS`, the `clip()` helper — unit-tested in `tests/`). Every non-empty text response updates `session.final_message` so `taskbridge` still sends the latest summary if the task is cancelled. Token usage is reported after each call via `session.usage`. Assistant messages are appended via `model_dump()` so provider-specific fields (like Gemini's thought signatures) are preserved across turns.

| File | Purpose |
|---|---|
| `serve.py` | Agent loop and tool definitions |
| `taskbridge.py` | Serve protocol implementation (stdlib + `websockets` only) |
| `requirements.txt` | Pinned `openai` and `websockets` dependencies |
| `submission.yaml` | Model declaration, build command, and server startup command |
| `tests/` | Offline tests for `serve.py`, `taskbridge.py`, and the example client and solver — unit tests, plus loopback tests of the Relay and the client, and boot tests of all three entry points |
| `examples/` | Walkthroughs, starting with running the harness locally |
| `ROADMAP.md` | The real backlog: tests, docs, and features, in order |
| `CONFIGURATION.md` | Every configuration knob with its default, read from the code |
| `CONTRIBUTING.md` | Setup, the exact CI checks, and PR expectations |
| `SECURITY.md` | Scope and reporting route \u2014 the harness executes model-issued commands by design |

## Customizing

Because the OpenAI SDK reads `OPENAI_BASE_URL` and `OPENAI_API_KEY` (which the evaluator sets for every model), you can switch models just by changing `model_api` in `submission.yaml`.

- For models with smaller context windows, set a lower `MAX_OUTPUT_TOKENS` (default `32000`) under `env:` in `submission.yaml`.
- To try it locally, set `MODEL_NAME=gemini-3.8-flash` and put your Gemini key in `OPENAI_API_KEY`, with `OPENAI_BASE_URL` set to Gemini's OpenAI-compatible endpoint (details in `examples/local-run.md`). The shipped `submission.yaml` declares the sponsored `google-cloud/gemini-3.8-flash` entry, which needs no key; if you submit artifacts generated from a local run, set `model_api: gemini/gemini-3.8-flash` in your copy instead — and always submit with the same `model_api` you generated the artifacts with.
- Always generate your `artifacts/` with the same `model_api` you submit.

To keep the code small, this harness omits task MCP tools (so `kit check` prints a warning at the `mcp` stage), streaming, and compaction into notes (it only cuts old tool results once the context is full).

## Provenance and license

Plainly: this harness is built on the eval-kit baseline published by Google. `serve.py`, `taskbridge.py`, and `submission.yaml` retain their original "Copyright 2026 Google LLC" headers, licensed under the **Apache License 2.0** named in those headers. The repo as a whole is licensed under the Apache License 2.0 — see `LICENSE` — so the repo license and the file headers agree.

## Citation

If you use this harness in evaluation work, please cite it — GitHub's "Cite this repository" button reads `CITATION.cff`.

