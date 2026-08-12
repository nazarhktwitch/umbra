"""Recursion: direct, mutual, with list processing."""


def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)


def is_even(n):
    if n == 0:
        return True
    return is_odd(n - 1)


def is_odd(n):
    if n == 0:
        return False
    return is_even(n - 1)


def sum_list(values):
    if not values:
        return 0
    return values[0] + sum_list(values[1:])


def main():
    return {
        "factorial": factorial(10),
        "even20": is_even(20),
        "odd20": is_odd(20),
        "sum": sum_list(list(range(1, 101))),
    }
