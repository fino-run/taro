TEXT = """
Put build targets in order.

`main FILE [TARGET...]` reads the file FILE. Each line names a target and what it needs:

    app: lib util
    lib: util   # a comment

Names are separated by one or more spaces. `#` starts a comment that runs to the end of the line. Skip lines that are empty once the comment is gone. A target can appear on several lines, which add up. A name that is only needed by others is a target that needs nothing.

Print the targets one on each line, so that each comes after everything it needs. Whenever several could come next, take the first in byte order. With TARGETs given, print only those and what they need, directly or not.

If a TARGET is not in the file, print `unknown target: NAME` for the first such one and nothing else, and exit with code 2.

If what is to be printed cannot be ordered because of a cycle, print nothing but `cycle: ` and the names that could not be ordered, in byte order, separated by spaces, and exit with code 1. A name that needs something in a cycle cannot be ordered either.
"""
SAMPLE = (["deps.txt", "app"], {"deps.txt": "app: lib util\nlib: util   # a comment\n\ndocs: app\nutil:\n"})


def solve(args, files):
    needs = {}
    for line in files[args[0]].split("\n"):
        line = line.split("#")[0].strip()
        if not line:
            continue
        name, rest = line.split(":")
        needs.setdefault(name.strip(), set()).update(rest.split())
    for n in [n for s in needs.values() for n in s]:
        needs.setdefault(n, set())
    for t in args[1:]:
        if t not in needs:
            return f"unknown target: {t}\n", 2
    want, todo = set(), list(args[1:] or needs)
    while todo:
        n = todo.pop()
        if n not in want:
            want.add(n)
            todo += needs[n]
    out = []
    while True:
        ready = [n for n in want if n not in out and needs[n] <= set(out)]
        if not ready:
            break
        out.append(min(ready))
    left = sorted(want - set(out))
    return ("cycle: " + " ".join(left) + "\n", 1) if left else ("".join(n + "\n" for n in out), 0)


def cases(rng):
    yield ["d"], {"d": "a: b\nb: a\nc: a\nd: e\n"}
    yield ["d", "d"], {"d": "a: b\nb: a\nc: a\nd: e\n"}
    yield ["d", "zz", "yy"], {"d": "a: b\n"}
    yield ["d"], {"d": "b:\na:\nB:\na-1:\na.1:\n"}
    yield ["d"], {"d": "a: z\na:   y  x\n# only a comment\nx: z#no space\n"}
    yield ["d"], {"d": "a: a\nb:"}
    yield ["d", "c", "a"], {"d": "c: b\nb: a\na:\nz: c\n"}
    for _ in range(4):
        names = [f"{rng.choice('abcxyz')}{i}" for i in range(12)]
        rng.shuffle(names)
        lines = [f"{n}: " + " ".join(rng.sample(names[:i], min(i, rng.randrange(0, 4)))) for i, n in enumerate(names)]
        if rng.random() < .4:
            lines.append(f"{names[2]}: {names[9]}")
        rng.shuffle(lines)
        yield ["d"] + rng.sample(names, rng.randrange(0, 3)), {"d": "\n".join(lines) + "\n"}
