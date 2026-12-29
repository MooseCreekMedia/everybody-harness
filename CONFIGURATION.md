# Configuration reference

Every knob in the harness, with its default read from the code
(`serve.py` / `taskbridge.py`), not from memory. Two kinds: environment
variables, set by whoever runs the harness, and constants in `serve.py`
and `taskbridge.py`, changed by editing the file.

## Environment

| Variable | Default | What it does |
|---|---|---|
| `MODEL_NAME` | \u2014 (required) | Model identifier sent to the endpoint. `serve.py` reads it at import time and fails if it is unset. |
| `OPENAI_BASE_URL` | SDK default | Endpoint for the chosen model. Set by the evaluator in normal use. |
| `OPENAI_API_KEY` | \u2014 | Key for the endpoint. Set by the evaluator in normal use. |
| `REASONING_EFFORT` | `max` for model names containing `claude`, `glm`, `gpt-6`, or `deepseek-v4`; `high` otherwise | Reasoning effort sent with each call. Set it to override the per-model default (Gemini refuses `max`). |
| `MAX_OUTPUT_TOKENS` | `32000` | Cap on each model call's output. Lower it for a small context window. |
| `PORT` | `8765` | TCP port the taskbridge server listens on. |
| `HARNESS_TRACE_FILE` | — (unset: tracing off) | Path of the structured run trace. When set, `serve.py` appends one JSON Lines record per event — `run_start`, `tool_call`, `tool_result`, `retry`, `context_trim`, `nudge`, `wrap_up`, `usage`, `final`, plus `cancelled` when the run is cancelled at the deadline and `error` when an error ends the run — a non-retryable model error, or anything else that escapes the loop, such as a malformed reply — (both carry the latest summary, so every run's trace has a closing record). The `retry` event has two sources: a retryable model error, with `status`, `wait_sec`, and `error`; and a model call cut short by the wrap-up deadline, with `reason="timeout"` and no wait — the retry is immediate. Each record carries a `time` timestamp. Point it next to the task artifacts, e.g. `artifacts/run-trace.jsonl`. An unwritable path is silently ignored and never breaks the run. |

## Constants in `serve.py`

| Constant | Default | What it does |
|---|---|---|
| `WRAP_UP_SEC` | `240` | This long before the task deadline, any in-flight call is cancelled and the model is asked for its final summary. |
| `RESULT_CHARS` | `20000` | A longer tool result has its middle cut, keeping the start and the end. |
| `CUT_KEEP` | `1000` | When the endpoint reports the context is full, the older half of long tool results is trimmed to this many characters and the call is retried. |
| `RETRY_WAITS` | `(5, 15, 30, 60, 120)` seconds | Backoff between retries once the SDK's own quick retries are exhausted; retries stop before the wrap-up deadline — a retry inside the wrap-up window is immediate, so the final summary still gets its chance. |
| `MAX_NUDGES` | `3` | Times in a row an empty or truncated reply gets a "continue" nudge before the run stops. |

## Constants in `taskbridge.py`

| Constant | Default | What it does |
|---|---|---|
| `MAX_FRAME` | `16 MiB` | One protocol message, in either direction. The evaluator counts a longer message as malformed, or closes the connection. |
| `MAX_HTTP_BYTES` | `10,000,000` | An `http` request's body; a larger MCP body is refused with 413. |
| `MAX_WRITE_BYTES` | `10,000,000` | One `write_file`'s data. |
| `MAX_TIMEOUT_SEC` | `600` | A longer `exec` or `http` timeout is cut to this. |
| `MAX_FINAL_CHARS` | `1,000,000` | A longer final message is cut, so `done` fits in one message. |
| `WRITE_CHUNK` | `4 MiB` | `write_file` sends a larger file in parts of this size, under `MAX_WRITE_BYTES`. |
| `MAX_LINE` | `32 MiB` | `run_process` skips a longer line of subprocess output. |
| `MAX_HEAD` | `64 KiB` | The Relay's limit on a request line and headers. |
| `MAX_BODY` | `64 MiB` | The Relay's limit on a request body (a `write_file` body holds a whole file as base64 JSON). |
