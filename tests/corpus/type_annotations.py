"""Type annotations and typing constructs (runtime-visible via __annotations__)."""

from __future__ import annotations

from typing import Optional, Union


def annotated(a: int, b: str = "x") -> list[str]:
    return [b] * a


class Typed:
    attr: int = 5
    maybe: Optional[str] = None
    union: Union[int, str] = 1


def main():
    obj = Typed()
    result = annotated(2, "y")
    anns = {k: v for k, v in Typed.__annotations__.items() if k == "attr"}
    return {
        "result": result,
        "attr_ann": anns["attr"],
        "maybe": obj.maybe,
        "ret_ann": annotated.__annotations__["return"],
    }
