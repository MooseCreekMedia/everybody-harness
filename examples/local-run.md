# Running the harness locally

The harness normally runs under an evaluator, which sets `OPENAI_BASE_URL`
and `OPENAI_API_KEY` for the chosen model and connects over the taskbridge
protocol. You can also run it on your own machine against a Gemini model.

## 1. Install

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Set the three variables the run actually reads

`serve.py` reads `MODEL_NAME` at import time and builds its client from
the OpenAI SDK's variables — it never reads `submission.yaml` (that file
is for the evaluator's submit path). For a Gemini model, point the SDK
at Google's OpenAI-compatible endpoint with your Gemini API key:

```bash
export MODEL_NAME=gemini-3.8-flash
export OPENAI_API_KEY=<your Gemini API key from Google AI Studio>
export OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
```

Your Gemini key goes in `OPENAI_API_KEY` — the OpenAI SDK reads that
variable, not `GEMINI_API_KEY`. The `google-cloud/<id>` model entry in
the shipped `submission.yaml` is the sponsored endpoint used for
submitted runs and needs no key; the `gemini/<id>` form is the local
equivalent, so if you later submit artifacts from this local run, set
`model_api: gemini/gemini-3.8-flash` there. **Submit with the same
`model_api` you generated your `artifacts/` with** — do not mix them.

## 3. Start the server

```bash
python serve.py
```

`serve.py` reads `MODEL_NAME` at startup, builds its client from
`OPENAI_BASE_URL` / `OPENAI_API_KEY`, and serves the taskbridge protocol
(default port 8765; override with `PORT`). An evaluator — or a taskbridge
client of your own — connects and hands it tasks one at a time.

## 4. Smaller context windows

If the model you point it at has a smaller context window, lower
`MAX_OUTPUT_TOKENS` (default `32000`) under `env:` in `submission.yaml`.
Long tool results are middle-truncated at 20,000 characters
(`RESULT_CHARS` in `serve.py`), and once the context is full the older half
of long tool outputs is trimmed to 1,000 characters (`CUT_KEEP`).
