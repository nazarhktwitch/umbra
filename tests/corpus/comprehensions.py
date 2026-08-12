"""Comprehensions: list/dict/set/gen with conditions and nesting."""


def main():
    squares = [x * x for x in range(10)]
    even_squares = [x * x for x in range(10) if x % 2 == 0]
    d = {k: k * k for k in "abc"}
    s = {x % 5 for x in range(20)}
    nested = [[x + y for x in range(3)] for y in range(3)]
    flat = [z for row in nested for z in row]
    return {
        "squares": squares,
        "even": even_squares,
        "dict": d,
        "set": sorted(s),
        "nested": nested,
        "flat": flat,
    }
