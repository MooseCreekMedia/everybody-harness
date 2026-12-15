# Configuration reference

Every knob in the harness, with its default read from the code
(`serve.py` / `taskbridge.py`), not from memory. Two kinds: environment
variables, set by whoever runs the harness, and constants in `serve.py`,
changed by editing the file.

## Environment

| Variable | Default | What it does |
|---|---|---|
| `MODEL_NAME` | \u2014 (required) | Model identifier sent to the endpoint. `serve.py` reads it at import time and fails if it is unset. |
| `OPENAI_BASE_URL` | SDK default | Endpoint for the chosen model. Set by the evaluator in normal use. |
| `OPENAI_API_KEY` | \u2014 | Key for the endpoint. Set by the evaluator in normal use. |
| `REASONING_EFFORT` | `max` for model names containing `claude`, `glm`, `gpt-6`, or `deepseek-v4`; `high` otherwise | Reasoning effort sent with each call. Set it to override the per-model default (Gemini refuses `max`). |
| `MAX_OUTPUT_TOKENS` | `32000` | Cap on each model call's output. Lower it for a small context window. |
| `PORT` | `8765` | TCP port the taskbridge server listens on. |
| `HARNESS_TRACE_FILE` | — (unset: tracing off) | Path of the structured run trace. When set, `serve.py` appends one JSON Lines record per event — `run_start`, `tool_call`, `tool_result`, `retry`, `context_trim`, `nudge`, `wrap_up`, `usage`, `final` — each with a `time` timestamp. Point it next to the task artifacts, e.g. `artifacts/run-trace.jsonl`. An unwritable path is silently ignored and never breaks the run. |

## Constants in `serve.py`

| Constant | Default | What it does |
|---|---|---|
| `WRAP_UP_SEC` | `240` | This long before the task deadline, any in-flight call is cancelled and the model is asked for its final summary. |
| `RESULT_CHARS` | `20000` | A longer tool result has its middle cut, keeping the start and the end. |
| `CUT_KEEP` | `1000` | When the endpoint reports the context is full, the older half of long tool results is trimmed to this many characters and the call is retried. |
| `RETRY_WAITS` | `(5, 15, 30, 60, 120)` seconds | Backoff between retries once the SDK's own quick retries are exhausted; retries stop before the wrap-up deadline. |
| `MAX_NUDGES` | `3` | Times in a row an empty or truncated reply gets a "continue" nudge before the run stops. |
