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

- [x] **Tests for `MCPClient.messages()`.** Evidence: the static
      parser is the whole JSON/SSE response path for every MCP call and
      no test referenced it. Now 8 tests in
      `tests/test_taskbridge_units.py`: plain JSON object, JSON array
      with non-dict entries filtered, single and multiple SSE blocks,
      multi-line `data:` joined, unparseable chunk skipped, block
      without data skipped. Dec 17, 2026.
- [x] **Tests for `_chunked()`.** Evidence: the Relay's chunked-body
      reader had no test feeding it a `StreamReader`. Now 7 tests:
      multi-chunk body with extension and trailer, empty body,
      malformed chunk-size line, chunk data not ending in CRLF,
      malformed trailer, too many trailers, over-max body (413, with
      `MAX_BODY` patched small). Dec 17, 2026.
- [x] **Tests for `lines()`.** Evidence: `run_process` streams
      subprocess output through this async generator and neither the
      oversized-line skip nor the trailing partial line had a test.
      Now 6 tests: lines without newlines, splits across chunks,
      oversized line skipped with resume, line exactly at max kept,
      trailing partial line, empty stream. Dec 17, 2026.
- [x] **Tests for `Session.read_file()`'s error branches.**
      Evidence: only the happy path was tested. Now 2 tests proving
      an evaluator error and a truncated (over-10 MB) file both raise
      `TaskError`, the latter naming the size. Dec 17, 2026.
- [x] **Tests for `Session.write_file()` chunking.** Evidence: the
      multi-part path was untested. Now 3 tests with `WRITE_CHUNK`
      patched to 3: append flags `False, True, True` across parts,
      parts reassemble to the input, empty data sends one empty chunk,
      a failed part raises `TaskError`. Dec 17, 2026.
- [x] **Tests for `Session.http()` validation.** Evidence: none of
      the pre-send rejections had a test. Now 7 tests: URL outside the
      task's MCP servers, unknown method, bad header types, non-bytes
      body, oversize body, evaluator error result — all with zero
      frames sent — plus the decoded happy path with the method
      uppercased. Dec 17, 2026.
- [x] **Tests for `Session.usage()` and `Session.log()`.**
      Evidence: no test asserted the frames they send. Now 4 tests
      over a recording fake websocket: log frame shape, log truncation
      at 20,000 characters, usage frame shape, negative token counts
      clamped to zero. Dec 17, 2026.
- [x] **Tests for `Session._read()` dispatch.** Evidence: four
      behaviors with no test. Now 4 tests over a fake frame-yielding
      websocket: matching result resolves the waiter, non-JSON frame
      skipped, result for an unknown id ignored, socket close fails
      pending requests with `Cancelled`. Dec 17, 2026.
- [x] **Tests for `Relay.mcp_url()` and `Relay.env()`.**
      Evidence: neither pure helper had a test. Now 4 tests: server
      name URL-quoted into the relay path, `TASK_RELAY_URL` and
      `NO_PROXY` set from a base env, existing `NO_PROXY` merged with
      local first, base dict not mutated. Dec 17, 2026.
- [x] **Tests for `MCPClient.rpc()`'s error branches.**
      Evidence: none of the `MCPError` paths or the session-id capture
      was tested. Now 10 tests over a stub `session.http`: truncated
      reply, HTTP >= 400, JSON-RPC error object, no matching answer,
      non-dict result, notify returns `None` without an id,
      `Mcp-Session-Id` captured, plus `initialize()` version recording
      with fallback and `list_tools()` pagination with normalization.
      Dec 17, 2026.
- [x] **Tests for `Session.__init__` construction.** Evidence:
      every test bypassed the constructor with a stub. Now 7 tests:
      numeric budget sets the deadline, non-numeric/zero/negative
      budgets mean no deadline, non-dict limits become `{}`, non-dict
      server entries dropped, non-list servers become `[]`, workdir
      default and override, missing instruction raises `KeyError`.
      Dec 17, 2026.

## Later

- [ ] **Tests for `recover()`'s wait-capping branch.** Evidence:
      coverage (Dec 18, 2026) shows `serve.py:273` never ran — when
      `time_left()` exceeds the wrap-up deadline, the retry wait is
      capped to `left - until`, but no test proves the cap (a capped
      wait is what leaves the wrap-up window intact).
- [ ] **Tests for `solve()`'s wrap-up append.** Evidence: coverage
      shows `serve.py:333-335` never ran — the `WRAP_UP` message is
      appended once, a `wrap_up` trace event fires, and the model call
      uses `tool_choice="none"` when the deadline is near.
- [ ] **Tests for `solve()`'s TimeoutError retry.** Evidence:
      coverage shows `serve.py:348-349` never ran — a model call that
      times out is retried instead of failing the run.
- [ ] **Tests for `solve()`'s nudge path.** Evidence: coverage shows
      `serve.py:390-402` never ran — an empty reply and a reply cut off
      at the output limit both nudge the model to continue, up to
      `MAX_NUDGES`, carrying the partial text forward.
- [ ] **Tests for `solve()`'s minutes-left annotation.** Evidence:
      coverage shows `serve.py:421-424` never ran — after each tool
      result the message gains a "[N minutes left]" line from
      `time_left()`.
- [ ] **Tests for `Session.request()`'s failure paths.** Evidence:
      coverage shows `taskbridge.py:197, 210-216, 242` never ran — a
      request on a cancelled session raises `Cancelled` before
      sending, a `ConnectionClosed` on send becomes `Cancelled`, and
      an oversize message raises `TaskError` at `_frame`.
- [ ] **Tests for `Session._read()`'s generic-exception branch.**
      Evidence: coverage shows `taskbridge.py:163-167` never ran — an
      unexpected error from the websocket iterator is logged to
      stderr and releases pending requests with `Cancelled`.
- [ ] **Tests for `read_request()`'s HTTP parsing.** Evidence:
      coverage shows `taskbridge.py:1246-1293` never ran — request
      line, header, `Content-Length`/`Transfer-Encoding`/`Expect`
      validation and the 100-continue handshake have no test.
- [ ] **Tests for `_chunked()`'s over-long line branches.** Evidence:
      coverage shows `taskbridge.py:1313-1314, 1329-1330` never ran —
      a chunk-size line and a trailer line that exceed the reader
      limit both raise `BadRequest`.
- [ ] **Tests for `run_process()` and `_stop()`.** Evidence:
      coverage shows `taskbridge.py:1457-1510, 1522-1528` never ran —
      the subprocess runner (stdin feed, stdout lines, stderr tail,
      stop before the deadline, process-group kill) has no test.
- [ ] **Tests for `_session()`'s connection handling.** Evidence:
      coverage shows `taskbridge.py:557-646` never ran — the first
      message must be a task, a handler error still sends `done` when
      a summary exists and `error` otherwise, and a clean handler
      answer reaches the evaluator as `done`.
- [ ] **Tests for `Session.http()`'s header-value validation.**
      Evidence: coverage shows `taskbridge.py:359` never ran — each
      header is passed through `_text`, so a NUL in a header value
      must raise `TaskError` with zero frames sent.
- [ ] **Tests for the `Relay`'s live serving path.** Evidence:
      coverage shows `taskbridge.py:656-949` never ran — `run()`,
      `serve()`, and the request handlers need a real loopback HTTP
      and WebSocket server to exercise; unit tests with fakes cannot
      reach them. Defer until a loopback-server fixture exists.