import re

TEXT = """
Pick versions that meet a range.

`main FILE RANGE` reads the file FILE, one version on each line, and prints those that meet RANGE, lowest first, one on each line, as they were written.

A version is `MAJOR.MINOR.PATCH`, whole numbers without extra zeros in front, and can have a pre-release part: `-` and one or more identifiers joined with `.`, such as `1.4.0-rc.2`. An identifier is ASCII letters, digits and `-`, and not empty. Skip empty lines. Before anything else, print `skipped: LINE` for each line that is not a version, in the order of the file. If a version occurs twice, print it once.

To compare two versions, compare major, minor and patch as numbers, in this order. If they are equal, a version with a pre-release part comes before the one without. Of two pre-release parts, compare the identifiers from left to right: two of digits only as numbers, any other two in byte order, and one of digits only comes before one that is not. If all are equal so far, the part with fewer identifiers comes first.

RANGE is one or more terms separated by single spaces, and a version has to meet all of them. A term is an operator and a version without a pre-release part, with nothing between them:

- `>=`, `>`, `<=`, `<` and `=` compare as above.
- `^` allows at least that version and below the next major one. With major 0, below the next minor one.
- `~` allows at least that version and below the next minor one.

A version with a pre-release part never meets a range, unless the argument `--pre` follows RANGE; then it is compared like the others.

If nothing meets RANGE, print `none` after any `skipped` lines and exit with code 1.
"""
SAMPLE = (["tags.txt", "^1.2.0"], {"tags.txt": "1.10.0\n1.2.0\nlatest\n1.3.0-rc.1\n2.0.0\n1.9.3\n1.2.0\n0.9.0\n"})


def parse(s):
    m = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*))?", s)
    if m:
        pre = [(0, int(i), "") if re.fullmatch("[0-9]+", i) else (1, 0, i) for i in m[4].split(".")] if m[4] else []
        return (int(m[1]), int(m[2]), int(m[3])), not pre, pre


def solve(args, files):
    found, out = {}, []
    for line in files[args[0]].split("\n"):
        v = line and parse(line)
        if v:
            found[line] = v
        elif line:
            out.append("skipped: " + line)

    def meets(v, term):
        op, text = re.match("([^0-9]+)(.*)", term).groups()
        low = parse(text)
        if op in "^~":
            a, b, _ = low[0]
            return v >= low and v < (((a + 1, 0, 0) if op == "^" and a else (a, b + 1, 0)), True, [])
        return {">=": v >= low, ">": v > low, "<=": v <= low, "<": v < low, "=": v == low}[op]
    hits = [s for s, v in sorted(found.items(), key=lambda x: x[1]) if (v[1] or "--pre" in args[2:]) and all(meets(v, t) for t in args[1].split(" "))]
    return "\n".join(out + (hits or ["none"])) + "\n", 0 if hits else 1


def cases(rng):
    f = {"v": "1.0.0\n1.0.0-alpha\n1.0.0-alpha.1\n1.0.0-alpha.beta\n1.0.0-beta\n1.0.0-beta.2\n1.0.0-beta.11\n1.0.0-rc.1\n0.3.0\n0.3.9\n0.4.0\n0.4.0-x\n0.0.5\n2.0.0-0\n"
              "2.0.0\n1.0.0-rc-1\n10.0.0\n9.9.9\n1.2.10\n1.2.9\n\n01.2.3\n1.2\n1.2.3-\n1.2.3-a..b\nv1.2.3\n1.2.3 \n1.0.0-Beta\n1.0.0-2\n1.0.0\n1.0.0-12"}
    for a in ([">=0.0.0"], [">=0.0.0", "--pre"], ["^0.3.0"], ["^0.3.0", "--pre"], ["^1.0.0"], ["^1.0.0", "--pre"], ["~1.2.9"], ["~0.0.5"], [">1.0.0 <10.0.0"], ["<=1.0.0 >0.3.0", "--pre"],
              ["=1.2.3"], ["=9.9.9"], [">10.0.0"], ["<1.0.0", "--pre"], [">=2.0.0 ^2.0.0", "--pre"]):
        yield ["v"] + a, f
    yield ["v", ">=0.0.0"], {"v": ""}
