"""Default arguments: mutable defaults, keyword-only, positional-only."""


def accumulate(value, acc=[]):
    acc.append(value)
    return acc


def combo(a, b=2, *args, c=3, d, **kwargs):
    return {"a": a, "b": b, "args": args, "c": c, "d": d, "kwargs": kwargs}


def posonly(a, b, /, c=0, *, d=1):
    return (a, b, c, d)


def main():
    first = accumulate(1)
    second = accumulate(2)
    one = combo(1, d=4, extra="x")
    two = combo(1, 2, 3, 4, c=30, d=40)
    three = posonly(1, 2, 3, d=5)
    four = posonly(1, 2)
    return {
        "shared_default": (first, second),
        "combo1": one,
        "combo2": two,
        "posonly": (three, four),
    }
