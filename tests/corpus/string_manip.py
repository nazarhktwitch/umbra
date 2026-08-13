"""String operations: methods, slicing, encoding, formatting."""


def main():
    s = "  Hello, World!  "
    methods = [
        s.strip(),
        s.lower(),
        s.upper(),
        s.replace("World", "Umbra"),
        s.split(","),
        ",".join(["a", "b", "c"]),
        s.count("o"),
        s.find("World"),
        s.startswith("  "),
        s.endswith("!  "),
    ]
    sliced = "abcdefgh"[::-1]
    encoded = "caf\u00e9".encode("utf-8")
    decoded = encoded.decode("utf-8")
    padded = "42".zfill(5)
    percent = "%.2f" % 3.14159
    dot = "{0}-{1}-{2}".format("x", "y", "z")
    names = ["alice", "bob"]
    joinmap = ";".join(n.title() for n in names)
    return {
        "methods": methods,
        "reversed": sliced,
        "bytes": decoded,
        "zfill": padded,
        "percent": percent,
        "dot": dot,
        "title": joinmap,
    }
