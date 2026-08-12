"""match statement: patterns, guards, sequences, mappings, or-patterns."""


def classify(value):
    match value:
        case 0:
            return "zero"
        case 1 | 2:
            return "small"
        case int() as n if n % 2 == 0:
            return f"even {n}"
        case {"type": "point", "x": x, "y": y}:
            return ("point", x, y)
        case [a, b, *rest]:
            return ("list", a, b, rest)
        case str() as s:
            return f"str:{s}"
        case _:
            return "other"


def main():
    cases = [
        0,
        2,
        5,
        {"type": "point", "x": 1, "y": 2},
        [1, 2, 3, 4],
        "hello",
        3.5,
    ]
    return [classify(c) for c in cases]
