"""__slots__: memory layout and attribute behavior."""


class Slotted:
    __slots__ = ("a", "b")

    def __init__(self, a, b):
        self.a = a
        self.b = b


class Inherited(Slotted):
    __slots__ = ("c",)

    def __init__(self, a, b, c):
        super().__init__(a, b)
        self.c = c


def main():
    s = Slotted(1, 2)
    i = Inherited(1, 2, 3)
    return {
        "slotted": (s.a, s.b),
        "inherited": (i.a, i.b, i.c),
        "has_dict": hasattr(s, "__dict__"),
        "slots": Slotted.__slots__,
    }
