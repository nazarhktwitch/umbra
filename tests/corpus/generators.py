"""Generators: yield, yield from, generator expressions."""


def countdown(n):
    while n > 0:
        yield n
        n -= 1


def chain(*iters):
    for it in iters:
        yield from it


def main():
    a = list(countdown(3))
    b = list(chain([1, 2], (3, 4)))
    c = list(x * x for x in range(5))
    d = sum(i for i in range(1, 101) if i % 2 == 0)
    return {"countdown": a, "chain": b, "genexpr": c, "sum_even": d}
