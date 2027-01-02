# Contributing

everybody-harness is research tooling in active use, maintained by one
person. Contributions are welcome; expectations are plain.

## Setup

```bash
pip install -r requirements.txt pytest coverage
```

## Checks

CI (`.github/workflows/smoke.yml`) installs the pinned dependencies,
compiles the modules and the examples, imports them, runs the unit tests under
coverage, enforces the per-file coverage floor (taskbridge.py 100%,
serve.py 99%, examples/taskbridge_client.py 99%,
examples/scripted_solve.py 90% — serve's, the client's, and the
solver's one uncovered line each is the `__main__` boot, proven by the
subprocess boot tests and the `--help` test instead of by coverage;
the solver's floor is 90 with branches measured — 18 statements and 2
branches, 18 of 20 — where its old statement-only floor read 94), and runs
the scripted example end to end on every push and pull request. Run
the same checks locally before opening a PR:

```bash
python -m py_compile serve.py taskbridge.py examples/taskbridge_client.py examples/scripted_solve.py
MODEL_NAME=smoke-test OPENAI_API_KEY=dummy python -m coverage run --branch -m pytest tests/ -q
python -m coverage report --include=taskbridge.py --fail-under=100
python -m coverage report --include=serve.py --fail-under=99
python -m coverage report --include=examples/taskbridge_client.py --fail-under=99
python -m coverage report --include=examples/scripted_solve.py --fail-under=90
python examples/scripted_solve.py & SOLVER_PID=$!
trap "kill $SOLVER_PID" EXIT
for i in $(seq 1 30); do
  python -c "import socket; socket.create_connection(('127.0.0.1', 8765), timeout=1)" 2>/dev/null && break
  sleep 1
done
python examples/taskbridge_client.py
```

(The environment values are dummies: `serve.py` reads `MODEL_NAME` and
builds its API client at import time; the evaluator supplies the real
values in use.)

## Pull requests

- One change per PR, with a short description of what changed and why.
- Keep the harness minimal: the project's value is a small, readable
  agent loop. A new configuration knob needs its reason stated in the
  PR description.
- Checks stay green; new behavior gets tests in `tests/`.
- The backlog lives in `ROADMAP.md` and the issue tracker; pick from
  there first.
