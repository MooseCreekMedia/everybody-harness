# Roadmap

Research tooling in active use. The items below are genuine gaps found by
reading the code and docs as a new user would — each is one commit or a
small series, and each lands only with its checks green.

## Done

- [x] Unit tests for the pure helpers (`tool`, `clip`, the shipped tool
      set) in `tests/`, running in CI on every push.
- [x] `examples/local-run.md` — running the harness outside an evaluator.
- [x] CI smoke workflow: install, compile, import, unit tests.

## Next

- [ ] **Tests for `marked()` and `shorten()`.** The cache-marking and
      context-trimming paths are the subtlest logic in `serve.py` and
      currently untested. `marked()` is pure; `shorten()` needs a stub
      session. Cover: which messages get cache marks for a Claude model
      vs. others, and that trimming keeps the first 1,000 characters
      (`CUT_KEEP`) of the older half of long tool outputs.
- [ ] **Configuration reference.** One table documenting every knob a
      user can actually turn — `MODEL_NAME`, `REASONING_EFFORT`,
      `MAX_OUTPUT_TOKENS`, `PORT`, `WRAP_UP_SEC`, `RESULT_CHARS`,
      `CUT_KEEP`, `RETRY_WAITS`, `MAX_NUDGES` — with defaults read from
      the code, not from memory.
- [ ] **Example taskbridge client.** A small client under `examples/`
      that connects to a running harness and submits one trivial task,
      so the protocol can be tried without a full evaluator.

## Later

- [ ] **Structured run trace.** An optional JSONL trace of a run (tool
      calls, retries, nudges, usage, final message) written next to the
      task artifacts, behind an environment flag, default off. The
      session already tracks most of this; the work is emitting it.
- [ ] **Type annotations on `serve.py`'s public functions**, matching the
      style `taskbridge.py` already uses.

## Blocked on the owner

- [ ] **License/provenance resolution.** `serve.py`, `taskbridge.py`,
      and `submission.yaml` carry Google LLC Apache-2.0 headers (the
      eval-kit baseline); the repo `LICENSE` is MIT. Which license
      governs the repo as a whole is the owner's call — see
      "Provenance and license" in the README. Not a code task.
