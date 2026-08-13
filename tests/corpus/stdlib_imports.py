"""Stdlib imports and usage: collections, itertools, functools, json, re."""

import collections
import functools
import itertools
import json
import re


def main():
    counter = collections.Counter("abracadabra")
    deque = collections.deque([1, 2, 3])
    deque.appendleft(0)
    deque.rotate(1)
    combos = list(itertools.combinations([1, 2, 3], 2))
    chain = list(itertools.chain.from_iterable([[1], [2, 3]]))
    reduced = functools.reduce(lambda x, y: x * y, [1, 2, 3, 4])
    encoded = json.dumps({"a": [1, 2], "b": "x"})
    decoded = json.loads(encoded)
    matched = re.match(r"(\d+)-(\d+)", "12-34")
    return {
        "counter": dict(counter),
        "deque": list(deque),
        "combos": combos,
        "chain": chain,
        "reduce": reduced,
        "json": decoded,
        "re": matched.groups() if matched else None,
    }
