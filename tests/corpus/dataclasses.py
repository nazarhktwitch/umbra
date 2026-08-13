"""dataclasses: fields, defaults, frozen, asdict, field() usage."""

from dataclasses import asdict, dataclass, field


@dataclass
class Point:
    x: float
    y: float = 0.0


@dataclass(frozen=True)
class Frozen:
    name: str
    tags: list = field(default_factory=list)


@dataclass
class WithOrder:
    a: int
    b: int

    def __post_init__(self):
        self.total = self.a + self.b


def main():
    p = Point(1.5, 2.5)
    f = Frozen("x")
    f.tags.append("t")
    w = WithOrder(2, 3)
    return {
        "point": (p.x, p.y),
        "asdict": asdict(p),
        "frozen": (f.name, f.tags),
        "total": w.total,
        "withorder_eq": WithOrder(1, 2) == WithOrder(1, 2),
    }
