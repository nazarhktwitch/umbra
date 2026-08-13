# Contributing

Thanks for helping with Umbra. This project's main quality gate is behavioral
fidelity: **no pass is considered ready until it passes differential tests on
the whole golden corpus.**

## Development environment

Requirements: Python 3.12+ and a Rust toolchain.

```console
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows (pwsh); use activate on POSIX
pip install -e ".[dev]"
```

## Checks

```console
ruff check .                        # lint
mypy .                              # type checking
pytest                              # unit + differential tests
cargo build                         # Rust workspace (runtime/rust)
cargo test
```

The corpus differential suite runs inside `pytest` via
`tests/test_identity_corpus.py`; you can also diff an existing build manually:

```console
python -m tests.differential.run_corpus --source tests/corpus --protected <dist>
```

## The golden corpus and the differential gate

- `tests/corpus/` holds ~29 self-contained programs covering closures,
  generators, `async`/`await`, decorators, dataclasses, context managers,
  multiple inheritance, `except*`, `*args`/`**kwargs`, comprehensions, walrus,
  `match`, annotations, f-strings, `__slots__`, and more (see the corpus
  README).
- Each module exposes `main()` returning literal-only data and may print
  deterministic output.
- The differential harness runs each module in a fresh subprocess, through the
  original and the protected build, and compares return value / stdout /
  raised exception.
- **Rule:** a pass that breaks even one corpus case must not be enabled by
  default in any profile. Add corpus modules for any construct your pass
  touches.

## Graceful degradation

Transforms must never silently change behavior. If a function cannot be safely
transformed (e.g. `yield`/`async` under control-flow flattening, heavy
`inspect.getsource` usage under rename), skip it with a warning and degrade to
a weaker but safe protection level - never crash, never emit different behavior.

## Commit guidance

- Small, focused commits; each lands with its tests and doc updates.
- Commit messages should be descriptive and explain why the change is made, not just what changed.
- Never commit `dist/`, `.venv/`, build artifacts, or credentials (see
  `.gitignore`).
