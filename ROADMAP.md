# Roadmap

Research tooling in active use. The items below are genuine gaps found by
reading the code and docs as a new user would — each is one commit or a
small series, and each lands only with its checks green.

## Done

- [x] Unit tests for the pure helpers (`tool`, `clip`, the shipped tool
      set) in `tests/`, running in CI on every push.
- [x] `examples/local-run.md` — running the harness outside an evaluator.
- [x] CI smoke workflow: install, compile, import, unit tests.
- [x] **License resolution.** The repo `LICENSE` is Apache-2.0,
      matching the Google LLC Apache-2.0 headers on the eval-kit
      baseline files (`serve.py`, `taskbridge.py`, `submission.yaml`).
      Owner decision, Dec 6, 2026.
- [x] Tests for `marked()` and `shorten()` in `tests/`: which messages
      get cache marks for a Claude model vs. others (and that the stored
      conversation is not mutated), and — with a stub session — that
      trimming keeps the first 1,000 characters (`CUT_KEEP`) of the
      older half of long tool outputs.
- [x] **Configuration reference.** `CONFIGURATION.md` documents every
      knob — the environment variables and the `serve.py` constants —
      with defaults read from the code. Dec 14, 2026.
- [x] **Example taskbridge client.** `examples/taskbridge_client.py`
      submits one trivial task to a running harness, and
      `examples/scripted_solve.py` answers it with a fixed script — no
      model, no evaluator. `examples/WALKTHROUGH.md` documents the run;
      a saved transcript is in `examples/example-run.txt`. Dec 14, 2026.
- [x] **Structured run trace.** `serve.py` emits an optional JSONL trace
      (`run_start`, `tool_call`, `tool_result`, `retry`, `context_trim`,
      `nudge`, `wrap_up`, `usage`, `final`) to the path named by
      `HARNESS_TRACE_FILE`, default off; an unwritable path never breaks
      the run. Covered by unit tests plus a fake-client `solve()` test
      asserting the full event sequence. Closes issue #3. Dec 15, 2026.
- [x] **Type annotations on `serve.py`'s public functions**
      (`tool`, `clip`, `marked`, `trace_event`, `run_tool`, `recover`,
      `shorten`, `solve`), matching the style `taskbridge.py` already
      uses. Dec 15, 2026.

- [x] **Tests for `run_tool()` and `recover()`'s remaining
      branches.** `run_tool()`: canonical-JSON rewrite, invalid and
      non-object arguments, unknown tool, read/write, `TaskError` as an
      error string. `recover()`: 400 context-full delegating to
      `shorten()`, non-retryable status, plain 400, exhausted waits.
      Dec 15, 2026.

- [x] **Tests for `taskbridge.py`'s pure helpers.** Evidence:
      `positive_int`, `time_share`, `mcp_allows`, `_seconds` and
      `_final` carry the protocol's limit logic and had no tests at
      all; `tests/` imported only `serve`. Now
      `tests/test_taskbridge_units.py`, 32 tests, also covering
      `_frame` and `_text`. Dec 16, 2026.
- [x] **Import-time trace-flag test.** Evidence: `HARNESS_TRACE_FILE`
      is read at import time (like `MODEL_NAME`); the tests monkeypatch
      `serve.TRACE_FILE` instead, so a regression in the env reading
      itself would pass unnoticed. Two tests now import `serve` in a
      fresh interpreter, with the variable set and unset. Dec 16, 2026.
- [x] **Exercise the examples in CI.** Evidence: `.github/workflows/
      smoke.yml` compiled only `serve.py` and `taskbridge.py` and ran
      `tests/`; the scripted example run documented in
      `examples/WALKTHROUGH.md` was never executed automatically. CI
      now starts the scripted solver, waits for port 8765, and runs
      `taskbridge_client.py`, which fails unless the solver's
      `output.txt` matches the counts recomputed from the fixture.
      README and CONTRIBUTING updated to describe the checks as they
      are now. Dec 16, 2026.
- [x] **Tests for `mcp_target()` and `_fields()`.** Evidence: both
      are pure helpers with real branches — `mcp_target()` builds the
      destination MCP URL and raises `TaskError` when the server URL
      already has a query; `_fields()` parses relay header lines and
      raises `BadRequest` on folded lines, bad token names, and control
      characters — and neither had any test (no reference in `tests/`).
      Now 13 tests in `tests/test_taskbridge_units.py`. Dec 16, 2026.
- [x] **Tests for `Session`'s request validation.** Evidence:
      `Session.exec` / `read_file` / `write_file` validate arguments
      through `_text`, `_seconds`, and `positive_int` before sending a
      frame, but the only coverage was the helpers in isolation; a
      malformed call (e.g. an empty command, a negative timeout) had no
      test proving the frame is never sent. Now 8 tests against a stub
      session (no websocket) that records frames: malformed calls raise
      `TaskError` with zero frames sent. Dec 16, 2026.

## Later

- [ ] **Tests for `MCPClient.messages()`.** Evidence: the static
      parser is the whole JSON/SSE response path for every MCP call —
      plain JSON object, JSON array, SSE `data:` blocks, multiple
      blocks, an unparseable chunk, a non-dict entry — and no test in
      `tests/` references it. Dec 17, 2026.
- [ ] **Tests for `_chunked()`.** Evidence: the Relay's chunked-body
      reader carries real branches — multi-chunk bodies, chunk
      extensions, trailer headers, a malformed chunk-size line, chunk
      data not ending in CRLF, too many trailers — and no test feeds
      it a `StreamReader`. Dec 17, 2026.
- [ ] **Tests for `lines()`.** Evidence: `run_process` streams
      subprocess output through this async generator, which skips
      oversized lines and yields a trailing partial line — neither
      behavior has a test. Dec 17, 2026.
- [ ] **Tests for `Session.read_file()`'s error branches.**
      Evidence: the happy path (base64 decode) is tested, but the two
      failures a real read hits — `ok: false` and a truncated
      (over-10 MB) file — have no test proving they raise `TaskError`.
      Dec 17, 2026.
- [ ] **Tests for `Session.write_file()` chunking.** Evidence:
      `write_file` splits data into `WRITE_CHUNK` parts and sets
      `append` on every part after the first, but the only test sends
      one small write — the multi-part path, including the size taken
      from the last part, is untested. Dec 17, 2026.
- [ ] **Tests for `Session.http()` validation.** Evidence: `http()`
      validates the URL against the task's MCP servers, the method
      against `HTTP_METHODS`, header types, body type and size — all
      before any frame is sent — and no test exercises any of those
      rejections. Dec 17, 2026.
- [ ] **Tests for `Session.usage()` and `Session.log()`.**
      Evidence: every model call reports usage and every retry logs
      through these two senders, but no test asserts the frame they
      send — including `log()`'s 20,000-character cap and `usage()`'s
      clamping of negative token counts to zero. Dec 17, 2026.
- [ ] **Tests for `Session._read()` dispatch.** Evidence: the
      reader loop resolves waiting futures on `result` frames, skips
      non-JSON frames, stops on `cancel`, and fails pending requests
      with `Cancelled` when the socket closes — four behaviors with no
      test. Dec 17, 2026.
- [ ] **Tests for `Relay.mcp_url()` and `Relay.env()`.**
      Evidence: both are pure helpers with real behavior — `mcp_url`
      URL-quotes the server name into the relay path, `env` sets
      `TASK_RELAY_URL` and merges `NO_PROXY` — and neither has a test.
      Dec 17, 2026.
- [ ] **Tests for `MCPClient.rpc()`'s error branches.**
      Evidence: `rpc()` raises `MCPError` on a truncated reply, an
      HTTP status >= 400, a JSON-RPC error object, and a body with no
      matching answer, and captures the `Mcp-Session-Id` header — none
      of it tested; `initialize()` and `list_tools()` build on `rpc`
      and are untested too. Dec 17, 2026.
- [ ] **Tests for `Session.__init__` construction.** Evidence:
      the constructor parses the deadline from
      `limits.agent_timeout_sec` and filters `mcp_servers` to dicts,
      but every test bypasses it with a stub — a non-numeric budget or
      a malformed server entry has no test proving it degrades to
      "no deadline" / "dropped". Dec 17, 2026.
