"""except*: structured exception groups."""


def main():
    results = []
    try:
        raise ExceptionGroup(
            "group",
            [ValueError("bad value"), TypeError("bad type"), KeyError("k")],
        )
    except* ValueError as e:
        results.append(("value", [str(x) for x in e.exceptions]))
    except* TypeError as e:
        results.append(("type", [str(x) for x in e.exceptions]))
    except* Exception as e:
        results.append(("rest", [str(x) for x in e.exceptions]))
    return results
