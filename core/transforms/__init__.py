"""Obfuscation transforms over the Umbra IR / AST."""

from core.transforms.arithmetic import ArithmeticPass
from core.transforms.base import ObfuscationPass, TransformContext
from core.transforms.constants import ConstantsPass
from core.transforms.control_flow import ControlFlowPass
from core.transforms.identity import IdentityPass
from core.transforms.junk import JunkPass
from core.transforms.optin import OptInPass
from core.transforms.rename.renamer import RenamePass
from core.transforms.split import SplitPass
from core.transforms.strings.string_protect import StringProtectPass
from core.transforms.vm import VMPass

__all__ = [
    "ArithmeticPass",
    "ConstantsPass",
    "ControlFlowPass",
    "IdentityPass",
    "JunkPass",
    "ObfuscationPass",
    "OptInPass",
    "RenamePass",
    "SplitPass",
    "StringProtectPass",
    "TransformContext",
    "VMPass",
]
