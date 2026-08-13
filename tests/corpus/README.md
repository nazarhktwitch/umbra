# Golden corpus

A set of small, **self-contained** Python programs used as the differential-test
golden set. Every protection pass must leave the behavior of *every* module in
this directory unchanged.

## Conventions

- Each module defines a `main()` callable. It may return any **literal-only**
  value (`None`, `bool`, `int`, `float`, `str`, `list`, `tuple`, `dict`, `set`,
  `frozenset`) and may write **deterministic** output to stdout.
- No randomness, no network access, no time-of-day dependence, no reading of
  files from the environment (except via `tempfile`), no custom objects in the
  return value (their `repr()` includes memory addresses and would make the
  comparison flaky).
- Modules are intentionally flat (no intra-corpus imports) so they can be run
  standalone with `runpy`.
- Each module must run in well under ~100 ms.

## Feature coverage

closures, generators, `async`/`await`, async generators, async context managers,
decorators, dataclasses, context managers, multiple inheritance, `except*`,
`*args`/`**kwargs`, comprehensions, walrus `:=`, `match`, type annotations,
f-strings, `__slots__`, lambdas, recursion, exceptions, default/positional-only
arguments, unpacking, string ops, arithmetic, conditionals, loops, attribute
access, operator overloading, stdlib imports, iteration protocol, numeric literals
(ints/floats/slices/subscripts/annotations and `match` on numbers).

## Adding a module

1. Add `tests/corpus/<feature>.py` following the conventions above.
2. Run `pytest tests/test_identity_corpus.py` - the module is automatically
   picked up by the differential harness.
3. The module is a spec: any pass that changes its behavior is rejected by CI.
