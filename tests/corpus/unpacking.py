"""Unpacking: tuple/list, star, nested, dict **."""


def main():
    a, b, c = (1, 2, 3)
    head, *tail = [10, 20, 30, 40]
    *init, last = (5, 6, 7)
    first, _, third = (1, 2, 3)
    d = {"x": 1, "y": 2}
    merged = {**d, "z": 3, **{"w": 4}}
    (p1, p2), (q1, q2) = ((1, 2), (3, 4))
    keys = [k for k, v in d.items()]
    return {
        "abc": (a, b, c),
        "head_tail": (head, tail),
        "init_last": (init, last),
        "first_third": (first, third),
        "merged": merged,
        "points": (p1, p2, q1, q2),
        "keys": keys,
    }
