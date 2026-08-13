"""Differential gate: the identity pass must leave every corpus module intact."""

from __future__ import annotations

from pathlib import Path

from core.transforms.identity import IdentityPass
from tests.differential.harness import diff_directory, format_outcome

CORPUS = Path(__file__).parent / "corpus"


def test_identity_roundtrip_on_corpus(tmp_path: Path) -> None:
    outcome = diff_directory(CORPUS, tmp_path / "dist", [IdentityPass()])
    assert outcome.passed, format_outcome(outcome)


def test_corpus_has_expected_coverage() -> None:
    modules = {p.name for p in CORPUS.glob("*.py")}
    expected = {
        "closures.py",
        "generators.py",
        "async_await.py",
        "decorators.py",
        "dataclasses.py",
        "context_managers.py",
        "multiple_inheritance.py",
        "except_star.py",
        "args_kwargs.py",
        "comprehensions.py",
        "walrus.py",
        "match.py",
        "numeric_literals.py",
        "type_annotations.py",
        "fstrings.py",
        "slots.py",
    }
    assert expected.issubset(modules), f"missing corpus modules: {expected - modules}"
    assert len(modules) >= 20, f"corpus too small: {len(modules)} modules"
