"""Umbra example: a small program to protect."""

import math

GREETING = "Hello"


def greet(name: str) -> str:
    return f"{GREETING}, {name}!"


def circle_area(radius: float) -> float:
    return math.pi * radius * radius


def main() -> dict:
    print(greet("world"))
    area = round(circle_area(2.0), 4)
    print(f"area(2.0) = {area}")
    return {"greet": greet("umbra"), "area": area}


if __name__ == "__main__":
    main()
