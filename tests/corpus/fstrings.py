"""f-strings: interpolation, format specs, nested expressions."""


def main():
    name = "world"
    value = 42
    pi = 3.14159
    fmt1 = f"hello {name}"
    fmt2 = f"{value:04d}"
    fmt3 = f"{pi:.2f}"
    fmt4 = f"value={value} name={name}"
    fmt5 = f"{name.upper()!r}"
    nested = f"{'inner' * 2}"
    width = 8
    fmt6 = f"{value:>{width}}"
    return [fmt1, fmt2, fmt3, fmt4, fmt5, nested, fmt6]
