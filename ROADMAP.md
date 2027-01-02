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

- [x] **Tests for `solve()`'s remaining branches and `recover()`'s
      wait cap.** Evidence: coverage (Dec 18, 2026) showed
      `serve.py:273, 333-335, 348-353, 390-402, 421-424` never ran —
      the retry-wait cap at the wrap-up deadline, the WRAP_UP append
      with `tool_choice="none"`, the TimeoutError retry, the retryable
      vs. non-retryable APIError paths, the nudge path up to
      `MAX_NUDGES`, and the minutes-left annotation. Now 10 tests;
      `serve.py` coverage 88% → 99% (only the `__main__` line
      remains). Dec 18, 2026.
- [x] **Tests for `taskbridge.py`'s remaining unit-testable branches.**
      Evidence: coverage showed `taskbridge.py:163-167, 197, 210-216,
      242, 1246-1293, 1313-1314, 1329-1330, 1373-1374, 1457-1510,
      1522-1528, 557-646, 359` never ran — `Session.request()`'s
      failure paths, `_read()`'s error branches, `_read_request()`'s
      HTTP parsing, `_chunked()`'s over-long lines, `run_process()`
      and `_stop()`, `_session()`'s connection handling, `http()`'s
      header validation, and `lines()`' mid-stream oversize handling.
      Now 35 tests; `taskbridge.py` coverage 62% → 85%. The Relay's
      live serving path still needs a loopback-server fixture and
      stays in Later. Dec 18, 2026.
- [x] **Tests for the `Relay`'s live serving path.** Evidence:
      coverage showed `taskbridge.py:656-949` never ran — `run()`,
      `serve_forever()`, and the Relay's request handling needed a
      real loopback HTTP and WebSocket server to exercise. Now
      `tests/test_taskbridge_relay.py`, 24 tests over a live
      127.0.0.1 Relay with a stub Session: lifecycle and token,
      `exec` / `read_file` / `write_file` happy paths, `_route`
      rejections (404/400/`ok: false`), the `_mcp` proxy (404/405/
      413/400/502, header filtering, URL building), `_handle` error
      mapping (400/400/500/503, relay survives each), plus a real
      WebSocket task through `serve_forever()`, `run()` swallowing
      `KeyboardInterrupt`, and `MCPClient.call_tool()`. One finding
      while writing the 503 test: `_handle`'s `except Cancelled`
      catches the harness's own `Cancelled` exception (a session
      cancelled mid-call), not `asyncio.CancelledError`, which still
      propagates out of `_handle` — standard task-cancellation
      semantics, no behavior change made. `taskbridge.py` coverage
      85% → 100%; test count 191 → 215. Dec 19, 2026.
- [x] **Boot test for `serve.py`'s entry point.** Evidence: the
      `__main__` line (`taskbridge.run(solve)`) was the repo's last
      uncovered line — it starts the real server, so no unit test
      could reach it, and CI only ever imported the module. One
      subprocess test now runs `python serve.py` with dummy
      credentials, waits for the `listening on <port>` line, then
      terminates it. Test count 215 → 216. (Coverage still reports
      `serve.py` at 99%: the line runs in the subprocess, outside the
      measuring process.) Dec 19, 2026.
- [x] **Docs synced to the checks and knobs as they are.** Evidence:
      README's `tests/` row still said "unit tests for the pure
      helpers" after three days of Session/MCPClient/Relay loopback
      tests, CONTRIBUTING's guidance covered only new pure helpers,
      and CONFIGURATION.md promised "every knob" but listed only
      `serve.py`'s constants — none of `taskbridge.py`'s nine limits
      appeared. All three fixed from the code. Dec 19, 2026.

- [x] **CI enforces the coverage floor.** Evidence: coverage is
      what refills this roadmap — the Dec 18 and Dec 19 sessions
      both worked from a coverage run — but the smoke workflow never
      measured it, so a future push that dropped coverage would still
      pass CI. The workflow now runs the unit tests under `coverage
      run` and fails unless `taskbridge.py` is at 100% and
      `serve.py` at 99% (serve's one uncovered line is the
      `__main__` boot, proven by the subprocess boot test instead of
      by coverage). The gate was proven to bite before landing:
      `--fail-under=100` on `serve.py` exits 2. README and
      CONTRIBUTING describe the check as it is now. Dec 20, 2026.

- [x] **Tests for the example client.** Evidence: the client's
      sandbox-confinement promise, its count recomputation, and its
      failure exits were exercised only by the happy-path end-to-end
      run. Now `tests/test_taskbridge_client.py`, 33 tests:
      `expected_report()` and `_short()`; `Sandbox._inside()`
      refusing `../` and absolute escapes; `read_file()` /
      `write_file()` truncation, append, and parent creation;
      `exec()` exit codes, stderr merge, timeout kill, output
      truncation; `run()` returning 1 on an error frame, a close
      without `done`, and a missing `output.txt` — plus two branches
      found while writing those: a failing sandbox call is reported
      to the harness as `ok: false` instead of crashing the client,
      and a `--help` smoke test for the entry point. Test count
      216 → 249, all passing locally. README's `tests/` row synced
      to the checks as they are now. Dec 21, 2026.

## Later

- [x] **Tests for `run()`'s remaining branches in the example client.**
      Evidence: coverage (Dec 22, 2026) showed
      `examples/taskbridge_client.py` at 88% — lines 126, 171, 173,
      180-182, 191-192, 198-207 never ran. Now
      `tests/test_taskbridge_client.py`, 6 new tests: the
      sandbox-recreate `rmtree` wiping a stale `output.txt`, the
      `log` / `usage` frame prints, the 150-second timeout exit (the
      timeout shortened only for that call), the `output.txt` match
      returning 0 (counts recomputed from the fixture independently
      of `expected_report()`), and `main()` passing parsed
      `--url` / `--sandbox` through and exiting with `run()`'s
      status. Test count 249 → 255. `taskbridge_client.py` coverage
      88% → 99% (only the `__main__` line remains, proven by the
      `--help` subprocess test). Dec 22, 2026.
- [x] **CI enforces the coverage floor for the example client.**
      Evidence: the smoke workflow's floor covered only `taskbridge.py`
      (100%) and `serve.py` (99%); `examples/taskbridge_client.py`
      was measured by the same coverage run but had no floor. The
      workflow now fails unless the client is at 99% (its one
      uncovered line is the `__main__` boot, proven by the `--help`
      subprocess test). The gate was proven to bite before landing:
      `--fail-under=100` on the client exits 2. README and
      CONTRIBUTING describe the floor as it is now. Dec 22, 2026.

- [x] **Tests for the scripted solver.** Evidence:
      `examples/scripted_solve.py` was the only Python file in the
      repo with no tests and no coverage measurement at all. Now
      `tests/test_scripted_solve.py`, 5 tests: `solve()` against a
      fake session — the real fixture's counts (3 / 15 / 10, 30
      bytes), a second input proving the counts are computed rather
      than hardcoded, an input without a trailing newline, and the
      call order — plus the `__main__` boot test (subprocess, waits
      for the `listening on <port>` line, terminates it), the same
      pattern as the `serve.py` boot test. Test count 255 → 260.
      `scripted_solve.py` coverage 0% (unmeasured) → 94% (only the
      `__main__` line remains, proven by the boot test). Dec 23, 2026.
- [x] **CI enforces the coverage floor for the scripted solver.**
      Evidence: the floor covered `taskbridge.py` (100%),
      `serve.py` (99%), and `examples/taskbridge_client.py` (99%);
      `examples/scripted_solve.py` appeared in no coverage report.
      The workflow now fails unless the solver is at 94% (18
      statements, so 17 of 18 is 94% — its one uncovered line is the
      `__main__` boot). The gate was proven to bite before landing:
      `--fail-under=95` on the solver exits 2. The compile step now
      covers the example files too. Dec 23, 2026.
- [x] **Docs synced to the checks as they are.** Evidence: README's
      CI sentence and `tests/` row and CONTRIBUTING's floor list and
      local-check commands still described the old three-file floor
      and "both entry points". All four now name the four-file floor
      (taskbridge.py 100%, serve.py 99%, taskbridge_client.py 99%,
      scripted_solve.py 94%) and the three boot-tested entry points.
      Dec 23, 2026.

## Later

- [x] **Fix the walkthrough's Python version floor.** Evidence:
      `examples/WALKTHROUGH.md` said "Python 3.10 or newer", but
      `examples/taskbridge_client.py:162` bounds the run with
      `async with asyncio.timeout(150)` — and `asyncio.timeout`
      was added in Python 3.11, so on 3.10 the client dies with
      `AttributeError` before sending anything. Everything else in
      the repo already uses `asyncio.wait_for`, and the pinned
      dependencies allow 3.10 (`openai` >= 3.10, `websockets` >=
      3.9), so the 3.11 floor comes from that one call alone. The
      doc now says 3.11 or newer with the reason, and CI runs the
      smoke job on 3.11 as well as 3.12 so the floor version is
      actually exercised. All four product files parse as 3.11
      (checked with `ast.parse(..., feature_version=(3, 11))`).
      Dec 24, 2026.

## Later

- [x] **Fix `local-run.md`'s Gemini setup: it names a key variable
      nothing reads, and never sets `MODEL_NAME`.** Evidence: step 2
      said `export GEMINI_API_KEY=<your key>` and step 3 runs `python
      serve.py`, but no code reads `GEMINI_API_KEY` — it appears only
      in README.md and local-run.md. `serve.py:98` builds
      `openai.AsyncOpenAI()` with no arguments, so the SDK reads
      `OPENAI_API_KEY` / `OPENAI_BASE_URL`. Following the doc literally
      crashes at import with `OpenAIError: Missing credentials...
      set the OPENAI_API_KEY...` (reproduced Dec 25, 2026). The doc
      also never set `MODEL_NAME`, which `serve.py:30` reads as
      `os.environ["MODEL_NAME"]` — unset, the import dies with
      `KeyError: 'MODEL_NAME'` (reproduced Dec 25, 2026). The doc now
      names the three variables the run actually needs —
      `MODEL_NAME=gemini-3.8-flash`, `OPENAI_API_KEY` holding the
      Gemini key, `OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`
      (Google's OpenAI-compatible endpoint, verified Dec 25, 2026) —
      and says `model_api` in `submission.yaml` is the kit's submit
      path, not what `serve.py` reads. The documented setup was
      booted and reached `listening on 8765` with a dummy key before
      landing. Dec 25, 2026.
- [x] **Fix README's local-run line: same wrong key name.**
      Evidence: line 57 told the reader to "put `GEMINI_API_KEY` in
      your environment" for a local run — the same crash as the
      local-run.md item above. Now names `MODEL_NAME`,
      `OPENAI_API_KEY`, and `OPENAI_BASE_URL`, pointing at
      local-run.md for details. Dec 25, 2026.
- [x] **Test: `serve.py` fails to import without `MODEL_NAME`.**
      Evidence: the import-time `KeyError` is a hard requirement
      local-run.md now documents, and no test pinned it — the same
      class as the Dec 16 import-time `HARNESS_TRACE_FILE` test. One
      fresh-interpreter subprocess test now asserts the import dies
      with `KeyError: 'MODEL_NAME'`. Test count 260 → 261, all
      passing locally. Dec 25, 2026.


- [x] **Trace closes on a cancelled run (`cancelled` event).**
      Evidence: a run cancelled at the deadline — the normal end of a
      timed-out task under an evaluator — leaves its trace ending at
      the last `tool_call` / `usage` event with no closing record
      (reproduced Dec 26, 2026: fake client blocked in `create()`,
      `solve()` cancelled mid-call, trace events were `['run_start']`
      only). A trace reader cannot tell that run from a killed
      process. `solve()` should catch `asyncio.CancelledError`, emit a
      `cancelled` event carrying the latest summary, and re-raise so
      `taskbridge`'s cancellation semantics are unchanged. Done
      Dec 26, 2026: `solve()`'s loop is wrapped in
      `try/except asyncio.CancelledError`, emitting `cancelled` with
      `chars` and the latest `final_message`, then re-raising; one
      test cancels a fake-client run mid-call and asserts the trace
      ends `... tool_result, cancelled` with the summary kept. Test
      count 261 → 262.
- [x] **Trace closes on a failed run (`error` event).** Evidence:
      the same class as the item above: a non-retryable model error
      (reproduced Dec 26, 2026 with a 403 `APIError` — `recover()`
      returns `False`, `solve()` re-raises, trace events were
      `['run_start']` only) also leaves the trace open. `solve()`
      should emit an `error` event carrying the error and the latest
      summary before the exception propagates. Done Dec 26, 2026: a
      second handler emits `error` with the truncated error string,
      `chars`, and the latest `final_message`, then re-raises; one
      test raises a 403 `APIError` and asserts the trace ends
      `run_start, error` with the summary kept. Test count
      262 → 263. CONFIGURATION.md and the `serve.py` trace comment
      now list all eleven events.

## Later

- [x] **Trace records a timed-out model call's retry (`retry`
      event).** Evidence: `solve()`'s `except asyncio.TimeoutError`
      path (`serve.py`, the `continue` after `wait_for`) retries the
      call with no trace event of its own — the Dec 18 test
      `test_solve_retries_after_model_call_timeout` pins the
      sequence `['run_start', 'usage', 'final']` and comments "The
      timed-out call leaves no trace event of its own." But
      CONFIGURATION.md says the trace records retries, and the Dec 26
      trace-closing work established that a trace reader should be
      able to reconstruct the run: a run with one timeout retry is
      currently indistinguishable from a clean run, and the retry
      count is under-reported. Done Dec 27, 2026: `solve()` emits a
      `retry` event with `reason="timeout"` on that path (no wait —
      the retry is immediate); the test now asserts the sequence
      `['run_start', 'retry', 'usage', 'final']` and the
      `reason="timeout"` field. The event list stays at eleven;
      CONFIGURATION.md notes the retry event's two sources.
      Commits 2f04d734 (code), 6e92e41b (test), 2a94e9c2 (docs).
- [x] **Fix README's `serve.py` line count: 428 is stale.**
      Evidence: README line 8 says "428 lines in `serve.py`"; the
      file is 445 lines as of Dec 27, 2026 (`wc -l`, counted this
      session) — the Dec 26 trace-closing handlers added 17 lines
      after the Dec 15 correction set the number to 428. Same class
      as the Dec 15 fix; count from the file, don't guess. Done
      Dec 27, 2026: README now says 449 lines — the timeout-retry
      commit added 4 lines after the count was taken. Commit
      f4fea826.

## Later

- [x] **Trace closes on any other run-ending error (`error` event).**
      Evidence: CONFIGURATION.md promises "every run's trace has a
      closing record", but `solve()`'s outer handlers cover only
      `asyncio.CancelledError` (`cancelled`) and `openai.APIError`
      (`error`) — any other exception escaping the loop leaves the
      trace open. Reproduced Dec 28, 2026 with a fake client: a
      `RuntimeError` from the model call left the trace at
      `['run_start']`, and a reply with an empty `choices` list
      raised `IndexError` and left it at `['run_start', 'usage']`.
      `solve()` should catch a plain `Exception` after the
      `APIError` handler, emit an `error` event carrying the
      truncated error string and the latest summary, and re-raise —
      `CancelledError` is a `BaseException`, so cancellation
      semantics are unchanged. Done Dec 28, 2026: the generic
      handler landed (19258143) with two tests (8c897d6b) — the
      RuntimeError case now closes `['run_start', 'error']`, the
      empty-choices case `['run_start', 'usage', 'error']`, both
      keeping the latest summary. CONFIGURATION.md's `error` wording
      widened to match (22b9b0b0); README's `serve.py` line count
      went stale again at 449, corrected to 462 (d4316f99). Test
      count 263 → 265. Coverage unchanged: `taskbridge.py` 100%,
      `serve.py` 99% (the `__main__` line only), client 99%,
      solver 94%.

## Later

- [x] **Cap the retry wait once the wrap-up window has started.**
      Evidence: reproduced Dec 29, 2026 with a fake session — 30
      seconds left, a 429 error, scheduled wait 120 seconds:
      `recover()` slept the full 120 seconds, past the task
      deadline, so the retry never happened and the run was
      cancelled mid-sleep instead. CONFIGURATION.md says retries
      stop before the wrap-up deadline, but the cap
      (`min(wait, left - until)`) only applied while `left > until`;
      inside the window there was no cap at all. Done Dec 29, 2026:
      `recover()` now caps the wait at `max(0, left - until)`
      whenever the time left is known, so a retry inside the window
      is immediate. Commits f9cfc106 (code), 428c5114 (tests — the
      Dec 18 test pinning the short wait inside the window now
      asserts the immediate retry, plus the 120 s / 30 s case),
      6a2f9abc (CONFIGURATION.md noting the immediate retry).
      Test count 265 → 266.
- [x] **`run_tool()` must not crash on a tool call missing
      `arguments` or `name`.** Evidence: reproduced Dec 29, 2026 —
      `{"name": "bash"}` with no `arguments` field raised
      `KeyError: 'arguments'`, which escaped `solve()`'s loop as a
      generic error and ended the run; a call with no `name` raised
      `KeyError: 'name'` the same way. `run_tool()`'s docstring
      promises any tool failure is returned as an error string for
      the model. Done Dec 29, 2026: both fields are read with
      `.get()` — a missing `arguments` field is treated like
      invalid JSON (the call is rewritten to `"{}"` and the model
      gets an error string), a missing `name` falls through to the
      unknown-tool error string. Commits 69905d84 (code), 6d5fab2c
      (tests). Test count 266 → 268.
- [x] **`marked()` must not crash on an empty conversation for
      Claude.** Evidence: reproduced Dec 29, 2026 — with
      `MODEL_NAME` containing `claude`, `marked([])` raised
      `IndexError` (`{0, len(out) - 1}` indexes `out[0]`).
      `solve()` never passes an empty list today, but the helper's
      contract accepts any list. Done Dec 29, 2026: `marked()`
      returns early when the list is empty. Commits 743f8c3e
      (code), f2943a21 (test). Test count 268 → 269.

## Later

- [x] **`solve()` must not crash on a malformed tool call.**
      Evidence: reproduced Dec 30, 2026 with a fake client — a
      tool call missing `arguments` raises `KeyError:
      'arguments'` from `solve()`'s own logging line, one missing
      `id` raises `KeyError: 'id'` when the tool message is built,
      and one missing `function` raises `KeyError: 'function'` —
      all before `run_tool()` ever sees the call. That bypasses
      the Dec 29 hardening of `run_tool()`, whose docstring
      promises any tool failure is returned as an error string for
      the model (`model_dump(exclude_none=True)` drops a `null`
      field, so a non-conforming endpoint can produce exactly
      these shapes). Done Dec 30, 2026: `solve()` reads the call
      with `.get()` and defaults — a missing `arguments` becomes
      `""` (so `run_tool()` answers `error: KeyError:
      'command'`), a missing `id` becomes `""`, a missing
      `function` becomes `{}` (`error: there is no tool named
      None`) — and the run continues to the model's summary.
      Commits 5c21011b (code), cc8376a7 (tests: three new tests,
      one per missing field). Test count 269 → 273.
- [x] **The minutes-left annotation must not go negative.**
      Evidence: reproduced Dec 30, 2026 with a fake session —
      300 seconds left at the loop check, the deadline passing
      during the tool call, so the annotation appended to the tool
      result reads `[-1 minutes left]`: wrong information fed to
      the model. Done Dec 30, 2026: clamped at zero in the same
      code commit (5c21011b), with a test asserting `[0 minutes
      left]` (cc8376a7).

## Later

- [x] **A model reply with no usage must skip usage reporting, not
      crash.** Evidence: branch coverage (Dec 31, 2026) shows
      `serve.py:364->379` never ran — every fake-client reply in
      `tests/test_harness_units.py` carries `_Usage()`, so the `if
      reply.usage:` false branch has no test. Nothing proves a
      reply with `usage=None` still completes the run with no
      `usage` frame sent and no `usage` trace event. Done Dec 31,
      2026: one test sets the reply's `usage` to `None` and asserts
      the run completes, no `usage` frame is sent, and the trace is
      `['run_start', 'final']`. Commit f161a5fa. Test count
      273 → 274.
- [x] **A result frame for an already-done future must be ignored.**
      Evidence: branch coverage (Dec 31, 2026) shows
      `taskbridge.py:159->139` never ran — `Session._read()`
      guards `future.set_result` with `if not future.done()`, but
      no test delivers a result for a future that already completed
      (e.g. timed out), where an unguarded `set_result` would raise
      `InvalidStateError` and kill the reader. Done Dec 31, 2026:
      one test pre-resolves the waiter, then delivers its result
      frame, and asserts the original result survives and the
      session still cancels cleanly. Commit 68deae57.
- [x] **A done future in `_waiting` must survive `_read()`'s
      cleanup.** Evidence: branch coverage (Dec 31, 2026) shows
      `taskbridge.py:176->175` never ran — the `finally` block
      guards `future.set_exception(Cancelled())` the same way, but
      no test ends `_read()` with an already-done future waiting.
      Done Dec 31, 2026: one test ends `_read()` with a pre-resolved
      waiter and asserts it keeps its result instead of failing.
      Commit 68deae57.
- [x] **A handler that finishes inside the cancel grace window must
      return its answer.** Evidence: branch coverage (Dec 31,
      2026) shows `taskbridge.py:625->628` never ran — `_session()`
      waits 2 s after a cancel, but every cancel test has a handler
      that outlives the wait, so the `work.done()` true side (the
      handler's answer returned instead of "(stopped: time is
      up)") has no test. Done Dec 31, 2026: one test whose handler
      waits for the cancel, sleeps 0.5 s, and returns "late answer"
      — asserted as the `done` final message. The first version of
      the test returned at once and passed without taking the
      branch (the handler beat the cancel branch entirely); the
      0.5 s sleep was added after a single-test coverage run showed
      lines 600-643 never ran. Commits 68deae57, 335442c3.
      `taskbridge.py` branch coverage is now 100% — the only
      remaining partial branches in the repo are the three
      `__main__` lines, each proven by a subprocess boot test.
- [x] **A reply header that is not `Mcp-Session-Id` must be
      ignored.** Evidence: branch coverage (Dec 31, 2026) shows
      `taskbridge.py:1057->1056` never ran — the only `rpc()`
      header test sends exactly `{"Mcp-Session-Id": "sess-1"}`;
      other headers (e.g. `Content-Type`) run the same loop with
      the `if` false, untested. Done Dec 31, 2026: one test sends a
      `Content-Type` header and asserts the result returns and no
      session id is captured. Commit 68deae57.
- [x] **`list_tools()` must stop at `max_pages`.** Evidence:
      branch coverage (Dec 31, 2026) shows
      `taskbridge.py:1140->1161` never ran — pagination always ends
      by `break` on a missing cursor; a server that keeps returning
      `nextCursor` past `max_pages` has no test proving the loop
      stops. Done Dec 31, 2026: one test calls `list_tools
      (max_pages=1)` against a server that always returns a cursor
      and asserts exactly one page is fetched. Commit 68deae57.
- [x] **A blank stderr line must not be logged by `run_process()`.**
      Evidence: branch coverage (Dec 31, 2026) shows
      `taskbridge.py:1486->1481` never ran — `pump_err()` guards
      `session.log()` with `if text:`, but every stderr test writes
      non-blank lines, so a blank line's skip has no test. Done
      Dec 31, 2026: one test writes `'oops\n\n'` to stderr and
      asserts only `"oops"` is logged while the tail keeps the blank
      line (`"oops\n"`). Commit 68deae57.
- [x] **An unknown frame kind must be ignored by the example
      client.** Evidence: branch coverage (Dec 31, 2026) shows
      `examples/taskbridge_client.py:177->163` never ran — `run()`'s
      dispatch has no `else`, so an unrecognized `type` falls
      through to the next frame, but no test sends one (e.g.
      `{"type": "ping"}`) before `done`. Done Dec 31, 2026: one
      test sends a `ping` frame, then a `log` frame, then `done`,
      and asserts the log line still prints and the run reaches
      `done`. Commit 951ae2a2. Test count 273 → 281, all passing
      locally (compile + import smoke with dummy env also green;
      scripted example exit 0 with counts matching: 3 lines /
      15 words / 10 unique, 30 bytes). Coverage unchanged on lines:
      `taskbridge.py` 100%, `serve.py` 99% (the `__main__` line
      only), client 99%, solver 94%.

## Later

- [x] **CI enforces the branch-coverage floor.** Evidence: the Dec 31
      session got `taskbridge.py` to 100% branch coverage, but the
      smoke workflow measures coverage without `--branch` — `python
      -m coverage run -m pytest tests/ -q` — so a branch regression
      would still pass CI and the achievement is unguarded. A
      branch-measured run (Jan 1, 2027) gives `taskbridge.py` 100%,
      `serve.py` 99% (only the `__main__` line and its branch),
      `examples/taskbridge_client.py` 99% (same), and
      `examples/scripted_solve.py` 90% (18 statements + 2 branches,
      the `__main__` line and its branch uncovered — the 94% floor
      was statement-only). The workflow and CONTRIBUTING's local
      commands should run coverage with `--branch` and enforce those
      four floors; README's floor list follows. Done Jan 1, 2027:
      smoke.yml runs `coverage run --branch` with floors 100/99/99/90
      (99d579d0); CONTRIBUTING's local commands and floor text match
      (bfafae5e); README's floor list reads 90 for the solver
      (c1c5be6b). Each gate was proven to bite before landing: the
      +1 thresholds exit 2 (serve/client/solver), and a partial test
      suite drops `taskbridge.py` to 85% and fails its 100 floor.
      Test count 281, all passing locally; scripted example exit 0
      with counts matching (3 / 15 / 10, 30 bytes).

## Later

- [x] **Tests: `serve_forever` serves a second task and survives an
      abrupt disconnect.** Evidence: `test_serve_forever_serves_a_task_
      over_websocket` serves exactly one task and cancels the server;
      nothing proves the "indefinitely" in `serve_forever`'s
      docstring — a second connection after a clean first, or a client
      that vanishes mid-task (the Dec 19 finding left
      `asyncio.CancelledError` propagation out of the per-connection
      path untested). A loopback probe (Jan 2, 2027, scripted handler)
      shows the behavior is correct: a second task completes after a
      clean first, and a task completes after a client disconnects
      mid-task — so this is a test gap, not a bug. Done Jan 2, 2027:
      two tests in `tests/test_taskbridge_relay.py` — a second task on
      a new connection after a clean first, and a task after a client
      disconnects mid-task (the handler sleeps 5 s, the client closes
      at 0.5 s; the cancel grace window runs, the server survives).
      A single-test coverage run confirmed the disconnect test drives
      the `_session` cancel branch (lines 621-641); the `625->628`
      partial is the grace-window true side, already covered by the
      Dec 31 test. The existing test now shares the `_wait_listening`
      helper. Commit e0b999cb. Test count 281 → 283.
- [x] **Fix README's `model_api` sentence: it names an entry that is
      not in `submission.yaml`.** Evidence: README line 57 says
      "`model_api: gemini/gemini-3.8-flash` in `submission.yaml` is
      only for artifacts you later submit. That entry runs locally
      only; submit it with a `google-cloud/<id>` model." But live
      `submission.yaml` declares `model_api:
      google-cloud/gemini-3.8-flash` — there is no
      `gemini/gemini-3.8-flash` entry in the file — and
      `examples/local-run.md` says "Submit with the same `model_api`
      you generated your `artifacts/` with — do not mix them", which
      the README sentence contradicts. Done Jan 2, 2027: the bullet
      now says the shipped file declares the sponsored
      `google-cloud/gemini-3.8-flash` entry and the `gemini/` form is
      only for artifacts generated from a local run, with the
      no-mixing rule restated. Commit caf5d982.
- [x] **CONTRIBUTING's local scripted-run snippet races the solver's
      listen.** Evidence: CI's scripted-run step waits for port 8765
      before running the client; CONTRIBUTING's local snippet runs the
      client immediately after backgrounding the solver, so on a slow
      machine the client fails with `ConnectionRefusedError` before
      the solver listens (that failure mode — client exit 1,
      `ConnectionRefusedError` against a port with nothing listening
      — was observed Jan 2, 2027; the exact snippet passed 10/10 on
      this machine, so the race is latent, not live). Done Jan 2,
      2027: the local snippet now waits for port 8765 and traps the
      solver kill, matching CI; the snippet was run verbatim and the
      client exited 0. Commit bffabfd9.
