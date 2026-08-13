"""Arithmetic: numeric semantics, precedence, big ints, float division."""

import math


def main():
    integer_div = 7 // 2
    true_div = 7 / 2
    mod = -7 % 3
    big = 2**100
    floats = 0.1 + 0.2
    precedence = 2 + 3 * 4**2
    floor = math.floor(2.7)
    ceil = math.ceil(2.1)
    sqrt = round(math.sqrt(2), 6)
    powmod = pow(2, 10, 1000)
    isclose = math.isclose(0.1 + 0.2, 0.3)
    abs_val = abs(-5)
    max_min = (max(1, 5, 3), min(1, 5, 3))
    return {
        "int_div": integer_div,
        "true_div": true_div,
        "mod": mod,
        "big": big,
        "floats": floats,
        "precedence": precedence,
        "floor": floor,
        "ceil": ceil,
        "sqrt": sqrt,
        "powmod": powmod,
        "isclose": isclose,
        "abs": abs_val,
        "max_min": max_min,
    }
