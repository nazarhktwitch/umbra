"""Differential gate: rename and string passes must preserve corpus behavior."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from core.transforms.base import ObfuscationPass
from core.transforms.rename.renamer import RenamePass
from core.transforms.strings.string_protect import StringProtectPass
from tests.differential.harness import diff_directory, format_outcome

CORPUS = Path(__file__).parent / "corpus"

PASS_CASES: list[Sequence[ObfuscationPass]] = [
    [RenamePass()],
    [StringProtectPass()],
    [RenamePass(), StringProtectPass()],
    [StringProtectPass(), RenamePass()],
]

PASS_IDS = ["+".join(pass_.name for pass_ in passes) for passes in PASS_CASES]


@pytest.mark.parametrize("passes", PASS_CASES, ids=PASS_IDS)
def test_differential_on_corpus(
    tmp_path: Path,
    passes: Sequence[ObfuscationPass],
) -> None:
    outcome = diff_directory(CORPUS, tmp_path / "dist", passes)
    assert outcome.passed, format_outcome(outcome)