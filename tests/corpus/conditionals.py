"""Conditionals: if/elif/else, ternary, chained comparisons, truthiness."""


def grade(score):
    if score >= 90:
        return "A"
    elif score >= 80:
        return "B"
    elif score >= 70:
        return "C"
    else:
        return "F"


def main():
    ternary = "yes" if 3 > 2 else "no"
    chained = 1 < 2 < 3 < 4
    not_chained = 1 < 2 > 3
    truthy = [bool(x) for x in (0, 1, "", "x", [], [1], None, (), (0,))]
    grades = [grade(s) for s in (95, 85, 75, 60)]
    single_line_if = 5 if True else 6
    return {
        "ternary": ternary,
        "chained": chained,
        "not_chained": not_chained,
        "truthy": truthy,
        "grades": grades,
        "single": single_line_if,
    }
