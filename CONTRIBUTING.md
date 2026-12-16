# Contributing

everybody-harness is research tooling in active use, maintained by one
person. Contributions are welcome; expectations are plain.

## Setup

```bash
pip install -r requirements.txt pytest
```

## Checks

CI (`.github/workflows/smoke.yml`) installs the pinned dependencies,
compiles both modules, imports them, runs the unit tests, and runs the
scripted example end to end on every push and pull request. Run the same
checks locally before opening a PR:

```bash
python -m py_compile serve.py taskbridge.py
MODEL_NAME=smoke-test OPENAI_API_KEY=dummy python -m pytest tests/ -q
python examples/scripted_solve.py & SOLVER_PID=$!
python examples/taskbridge_client.py
kill $SOLVER_PID
```

(The environment values are dummies: `serve.py` reads `MODEL_NAME` and
builds its API client at import time; the evaluator supplies the real
values in use.)

## Pull requests

- One change per PR, with a short description of what changed and why.
- Keep the harness minimal: the project's value is a small, readable
  agent loop. A new configuration knob needs its reason stated in the
  PR description.
- Checks stay green; new pure helpers get unit tests in `tests/`.
- The backlog lives in `ROADMAP.md` and the issue tracker; pick from
  there first.
