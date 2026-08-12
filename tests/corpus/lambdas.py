"""Lambdas: anonymous functions and higher-order usage."""


def compose(f, g):
    return lambda x: f(g(x))


def main():
    double = lambda x: x * 2
    mapped = list(map(lambda x: x + 1, [1, 2, 3]))
    filtered = list(filter(lambda x: x % 2 == 1, range(10)))
    inc = lambda x, y=1: x + y
    composed = compose(lambda x: x + 1, lambda x: x * 2)
    key_sort = sorted([(3, "a"), (1, "c"), (2, "b")], key=lambda t: t[1])
    return {
        "double": double(4),
        "mapped": mapped,
        "filtered": filtered,
        "default": inc(5),
        "composed": composed(4),
        "key_sort": key_sort,
    }
