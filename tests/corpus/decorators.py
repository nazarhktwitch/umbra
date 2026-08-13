"""Function and class decorators, decorators with arguments."""

import functools


def cache(func):
    store = {}

    @functools.wraps(func)
    def wrapper(*args):
        if args not in store:
            store[args] = func(*args)
        return store[args]

    return wrapper


def repeat(times):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            results = []
            for _ in range(times):
                results.append(func(*args, **kwargs))
            return results

        return wrapper

    return decorator


@cache
def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)


@repeat(3)
def shout(word):
    return word.upper()


@cache
class Tagged:
    kind = "tagged"


def main():
    return {
        "fib": fib(20),
        "shout": shout("hi"),
        "cls": Tagged.__name__,
        "tagged": Tagged().kind,
    }
