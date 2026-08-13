"""Closures: nested functions capturing enclosing-scope state."""


def make_counter(start: int):
    counter = {"n": start}

    def inc():
        counter["n"] += 1
        return counter["n"]

    def get():
        return counter["n"]

    return inc, get


def make_adder(x):
    return lambda y: x + y


def main():
    inc, get = make_counter(10)
    out = [get(), inc(), inc(), get()]
    add5 = make_adder(5)
    out.append(add5(7))
    out.append(add5(10))
    return out
