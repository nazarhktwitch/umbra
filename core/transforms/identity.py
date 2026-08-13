"""Identity pass: no-op placeholder proving the pipeline plumbing works."""

from __future__ import annotations

import ast

from core.transforms.base import ObfuscationPass, TransformContext


class IdentityPass(ObfuscationPass):
    """Parses the source and emits it again without changes.

    The pipeline itself performs the parse -> unparse round trip; this pass
    deliberately changes nothing so that the differential harness validates
    the whole pipeline before any real transformation is introduced.
    """

    name = "identity"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        return None
