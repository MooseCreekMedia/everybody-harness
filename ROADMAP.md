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

## Next

- [ ] **Tests for `run_tool()`.** Evidence (Dec 15, 2026): `tests/`
      covers `solve()`'s happy path but never calls `run_tool()`
      directly — its invalid-JSON-arguments rewrite, unknown-tool error,
      and `TaskError`-to-error-string branches are untested.
- [ ] **Tests for `recover()`'s remaining branches.** Evidence: the
      retry branch is now tested, but the 400 context-full branch
      (delegating to `shorten()`) and the non-retryable-status branch
      (returns `False`) are not.

## Later

- [ ] **Tests for `taskbridge.py`'s pure helpers.** Evidence:
      `positive_int`, `time_share`, `mcp_allows`, `_seconds` and
      `_final` carry the protocol's limit logic and have no tests at
      all; `tests/` imports only `serve`.
- [ ] **Import-time trace-flag test.** Evidence: `HARNESS_TRACE_FILE`
      is read at import time (like `MODEL_NAME`); the tests monkeypatch
      `serve.TRACE_FILE` instead, so a regression in the env reading
      itself would pass unnoticed.
- [ ] **Exercise the examples in CI.** Evidence: `.github/workflows/
      smoke.yml` compiles only `serve.py` and `taskbridge.py` and runs
      `tests/`; the scripted example run documented in
      `examples/WALKTHROUGH.md` is never executed automatically.
