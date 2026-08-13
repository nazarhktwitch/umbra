"""Context managers: with statement, custom __enter__/__exit__, exception flow."""

import contextlib


class Managed:
    def __init__(self, name):
        self.name = name
        self.events = []

    def __enter__(self):
        self.events.append("enter")
        return self

    def __exit__(self, exc_type, exc, tb):
        self.events.append("exit")
        return False


def main():
    events = []
    with Managed("a") as m:
        events.append(m.name)
    events.append("after")
    with contextlib.suppress(ZeroDivisionError):
        1 / 0
    events.append("suppressed")
    with contextlib.nullcontext() as _:
        events.append("null")
    try:
        with Managed("boom"):
            raise ValueError("inner")
    except ValueError as e:
        events.append(str(e))
    return events
