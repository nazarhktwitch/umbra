"""Multiple inheritance and MRO."""


class A:
    def who(self):
        return "A"

    def base(self):
        return "A.base"


class B:
    def who(self):
        return "B"

    def other(self):
        return "B.other"


class C(A, B):
    def who(self):
        return super().who() + "!C"


class D(B, A):
    pass


def main():
    c = C()
    d = D()
    return {
        "C.who": c.who(),
        "C.base": c.base(),
        "C.other": c.other(),
        "C.mro": [k.__name__ for k in C.__mro__],
        "D.who": d.who(),
        "D.mro": [k.__name__ for k in D.__mro__],
    }
