"""Numeric literals: ints, floats, slices, subscripts, annotations, match on numbers."""


def next_index(indices):
    return indices[2:][1]


def main():
    grid = [[i * 10 + j for j in range(3)] for i in range(3)]
    row = grid[1]
    cell = grid[2][1]
    total = sum(sum(r) for r in grid)

    values = [2.5, 7.75, -1.0, 1e3, 0.0]
    scaled = [v * 2.0 for v in values]
    produced = []
    for index in range(len(values)):
        produced.append(values[index - 1] * 3)
    for index in range(len(values)):
        produced.append(values[index + 1 : index + 2])
    produced = [pair for pair in produced if pair]

    ratio = 7 / 2
    floored = 7 // 2
    remainder = 7 % 3
    power = 2**8
    negative = -5
    big = 123456789012345678901234567890
    hexed = 0xFF
    binary = 0b1010
    octed = 0o17
    scientific = 6.02e23

    match total:
        case 45:
            tag = "sum45"
        case _:
            tag = "other"

    checks = {
        "row": row,
        "cell": cell,
        "total": total,
        "scaled": scaled,
        "ratio": ratio,
        "floored": floored,
        "remainder": remainder,
        "power": power,
        "negative": negative,
        "big": big,
        "hexed": hexed,
        "binary": binary,
        "octed": octed,
        "scientific": scientific,
        "slice": next_index([0, 1, 2, 3, 4]),
        "tag": tag,
    }
    if negative < 0:
        checks["negative_branch"] = "neg"
    else:
        checks["negative_branch"] = "pos"
    if big > 1e10:
        checks["big_branch"] = "big"
    return checks
