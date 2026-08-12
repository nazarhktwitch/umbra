"""Operator overloading: __add__, __mul__, __repr__, __eq__, __lt__, __len__."""


class Vec:
    def __init__(self, x, y):
        self.x = x
        self.y = y

    def __add__(self, other):
        return Vec(self.x + other.x, self.y + other.y)

    def __mul__(self, scalar):
        return Vec(self.x * scalar, self.y * scalar)

    def __eq__(self, other):
        return isinstance(other, Vec) and (self.x, self.y) == (other.x, other.y)

    def __lt__(self, other):
        return (self.x, self.y) < (other.x, other.y)

    def __len__(self):
        return 2

    def __repr__(self):
        return f"Vec({self.x},{self.y})"


class Sequence:
    def __getitem__(self, idx):
        return [10, 20, 30][idx]

    def __len__(self):
        return 3


def main():
    a = Vec(1, 2)
    b = Vec(3, 4)
    c = a + b
    d = a * 3
    comparisons = [a == Vec(1, 2), a == b, a < b, b > a, a != b]
    seq = Sequence()
    items = [seq[0], seq[1:3], len(seq)]
    return {
        "add": c.x + c.y,
        "mul": (d.x, d.y),
        "cmp": comparisons,
        "repr": repr(a),
        "seq": items,
    }
