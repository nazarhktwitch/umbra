"""*args / **kwargs: positional and keyword variadic arguments."""


def collect(*args, **kwargs):
    return {"args": args, "kwargs": kwargs}


def mix(first, second=2, *rest, flag=True, **kw):
    return (first, second, rest, flag, kw)


def call_through(func, *args, **kwargs):
    return func(*args, **kwargs)


def main():
    r1 = collect(1, 2, x=3, y=4)
    r2 = mix(10, 20, 30, 40, flag=False, extra="e")
    r3 = mix(1)
    r4 = call_through(lambda a, b: a - b, 10, 4)
    return {
        "collect": (r1["args"], r1["kwargs"]),
        "mix": r2,
        "mix_default": r3,
        "through": r4,
    }
