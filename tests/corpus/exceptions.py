"""Exceptions: try/except/else/finally, custom exceptions, chaining."""


class AppError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def risky(flag):
    if flag == "zero":
        raise ZeroDivisionError("division by zero")
    if flag == "custom":
        raise AppError(42, "custom failure")
    if flag == "chain":
        raise ValueError("outer") from KeyError("inner")
    return "ok"


def guard(flag):
    events = []
    try:
        events.append("try:" + risky(flag))
    except ZeroDivisionError as e:
        events.append("zero:" + str(e))
    except AppError as e:
        events.append(f"app:{e.code}:{e}")
    except Exception as e:
        events.append(f"exc:{type(e).__name__}")
    else:
        events.append("else")
    finally:
        events.append("finally")
    return events


def main():
    out = []
    for flag in ("ok", "zero", "custom", "chain"):
        out.append((flag, guard(flag)))
    try:
        raise RuntimeError("r")
    except RuntimeError as e:
        msg = str(e)
    return {"out": out, "raised": msg}
