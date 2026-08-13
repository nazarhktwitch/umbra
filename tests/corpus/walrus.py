"""Walrus operator (:=)."""


def main():
    values = [1, 2, 3, 4, 5, 6]
    results = []
    while (n := len(values)) > 0:
        results.append(n)
        values.pop()
    pairs = [(x := i * i) for i in range(4)]
    if (total := sum(values)) is not None:
        results.append(total)
    return {"counts": results, "pairs": pairs, "total": total}
