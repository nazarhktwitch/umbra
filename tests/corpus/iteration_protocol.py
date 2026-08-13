"""Iteration protocol: __iter__/__next__, iter()/next()."""


class Countdown:
    def __init__(self, n):
        self.n = n

    def __iter__(self):
        return self

    def __next__(self):
        if self.n <= 0:
            raise StopIteration
        self.n -= 1
        return self.n


def main():
    direct = list(Countdown(3))
    i = iter(Countdown(4))
    stepped = [next(i), next(i)]
    pairs = list(zip(Countdown(5), range(3)))
    summed = sum(Countdown(6))
    return {"direct": direct, "stepped": stepped, "pairs": pairs, "sum": summed}
