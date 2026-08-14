"""Differential gate: every pass must preserve corpus behavior."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from core.transforms.arithmetic import ArithmeticPass
from core.transforms.base import ObfuscationPass
from core.transforms.constants import ConstantsPass
from core.transforms.control_flow import ControlFlowPass
from core.transforms.imports import ImportAliasPass
from core.transforms.junk import JunkPass
from core.transforms.rename.renamer import RenamePass
from core.transforms.split import SplitPass
from core.transforms.strings.string_protect import StringProtectPass
from core.transforms.vm import VMPass
from tests.differential.harness import diff_directory, format_outcome

CORPUS = Path(__file__).parent / "corpus"

PASS_CASES: list[Sequence[ObfuscationPass]] = [
    [RenamePass()],
    [ImportAliasPass()],
    [StringProtectPass()],
    [ConstantsPass()],
    [ArithmeticPass()],
    [JunkPass()],
    [ControlFlowPass()],
    [SplitPass()],
    [VMPass()],
    [RenamePass(), StringProtectPass()],
    [StringProtectPass(), RenamePass()],
    [RenamePass(), StringProtectPass(), ConstantsPass()],
    [StringProtectPass(), ConstantsPass(), JunkPass()],
    [JunkPass(), ControlFlowPass(), SplitPass()],
    [ArithmeticPass(), ConstantsPass(), StringProtectPass()],
    [ArithmeticPass(), ConstantsPass(), StringProtectPass(), RenamePass()],
    [RenamePass(), VMPass()],
    [ImportAliasPass(), RenamePass(), VMPass()],
    [RenamePass(), ImportAliasPass()],
    [
        ArithmeticPass(),
        ConstantsPass(),
        StringProtectPass(),
        JunkPass(),
        ControlFlowPass(),
        SplitPass(),
        RenamePass(),
    ],
    [
        ArithmeticPass(),
        ConstantsPass(),
        StringProtectPass(),
        JunkPass(),
        ControlFlowPass(),
        SplitPass(),
        RenamePass(),
        VMPass(),
    ],
]

PASS_IDS = ["+".join(pass_.name for pass_ in passes) for passes in PASS_CASES]


@pytest.mark.parametrize("passes", PASS_CASES, ids=PASS_IDS)
def test_differential_on_corpus(
    tmp_path: Path,
    passes: Sequence[ObfuscationPass],
) -> None:
    outcome = diff_directory(CORPUS, tmp_path / "dist", passes)
    assert outcome.passed, format_outcome(outcome)
