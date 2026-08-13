"""Loops: for/while, break/continue/else, enumerate/zip/reversed."""


def main():
    evens = []
    for i in range(10):
        if i % 2:
            continue
        if i > 6:
            break
        evens.append(i)
    else:
        evens.append("no-break")

    search = None
    while search is None:
        for item in [1, 5, 9]:
            if item == 5:
                search = item
                break
        else:
            search = "not found"

    zipped = list(zip([1, 2, 3], ["a", "b", "c"]))
    enum = list(enumerate(["x", "y", "z"], start=1))
    rev = list(reversed([1, 2, 3]))
    nested_sum = 0
    for row in ((1, 2), (3, 4)):
        for col in row:
            nested_sum += col
    iters = [x * 2 for x in range(5) if x != 2]
    counter = 5
    while_head = 0
    while counter:
        counter -= 1
        while_head += 1
    return {
        "evens": evens,
        "search": search,
        "zip": zipped,
        "enumerate": enum,
        "reversed": rev,
        "nested_sum": nested_sum,
        "iters": iters,
        "while_head": while_head,
    }
