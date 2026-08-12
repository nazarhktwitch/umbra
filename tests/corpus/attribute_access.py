"""Attribute access: properties, classmethod/staticmethod, getattr/setattr."""


class Widget:
    _secret = "default"

    def __init__(self, value):
        self._value = value
        self.__private = value * 2

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new):
        self._value = new

    @classmethod
    def make(cls, n):
        return cls(n)

    @staticmethod
    def describe():
        return "static"

    def private_value(self):
        return self.__private


class Sub(Widget):
    pass


def main():
    w = Widget.make(10)
    w.value = 20
    dynamic = getattr(w, "_secret")
    setattr(w, "_secret", "changed")
    after = getattr(w, "_secret")
    missing = getattr(w, "nope", "fallback")
    private = w.private_value()
    sub = Sub(5)
    return {
        "value": w.value,
        "dynamic": dynamic,
        "after": after,
        "missing": missing,
        "private": private,
        "static": Widget.describe(),
        "classmethod": Sub.describe(),
        "sub": sub.value,
        "attrs": sorted(a for a in dir(w) if not a.startswith("__")),
    }
