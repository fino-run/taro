TEXT = """
Summarize a web server's access log.

`main LOG` reads the file LOG. Each request is one line of six fields, separated by single spaces:

    2026-01-05T10:00:01Z GET /items?page=2 200 512 13ms

The fields are the time, the method, the target, the status, the size in bytes and the duration in whole milliseconds. A line is bad when it does not have six fields, when the status is not three digits starting with 1 to 5, when the size is not all digits, or when the duration is not digits followed by `ms`. Skip empty lines; they are not bad.

Print:

1. `requests: N`, the number of good lines, and `bad: N`, the number of bad lines, on two lines.
2. For each class of status that occurs, in order, a line such as `2xx: N`.
3. An empty line.
4. Up to three lines for the paths with the most requests: `PATH N avg Tms slowest Tms`. The path is the target without `?` and what follows it. `avg` is the mean duration, rounded down. Order by the number of requests, most first, then by path in byte order.

When there are no good lines, print only step 1.
"""
LOG = """2026-01-05T10:00:01Z GET /items?page=2 200 512 13ms
2026-01-05T10:00:02Z GET /items 200 498 10ms
2026-01-05T10:00:04Z POST /login 302 0 41ms

2026-01-05T10:00:09Z GET /missing 404 - 2ms
2026-01-05T10:00:11Z GET /about 404 90 2ms
"""
SAMPLE = (["log.txt"], {"log.txt": LOG})


def solve(args, files):
    good, bad, classes, paths = 0, 0, {}, {}
    for line in files[args[0]].split("\n"):
        if not line:
            continue
        f = line.split(" ")
        ok = len(f) == 6 and len(f[3]) == 3 and f[3].isdigit() and f[3][0] in "12345" and f[4].isdigit()
        if not ok or not f[5].endswith("ms") or not f[5][:-2].isdigit():
            bad += 1
            continue
        good += 1
        classes[f[3][0]] = classes.get(f[3][0], 0) + 1
        paths.setdefault(f[2].split("?")[0], []).append(int(f[5][:-2]))
    out = [f"requests: {good}", f"bad: {bad}"]
    if good:
        out += [f"{c}xx: {classes[c]}" for c in sorted(classes)] + [""]
        top = sorted(paths.items(), key=lambda p: (-len(p[1]), p[0]))[:3]
        out += [f"{p} {len(t)} avg {sum(t) // len(t)}ms slowest {max(t)}ms" for p, t in top]
    return "\n".join(out) + "\n", 0


def cases(rng):
    at = "2026-01-05T10:00:01Z"
    yield ["a.log"], {"a.log": ""}
    yield ["a.log"], {"a.log": "nonsense\n\n"}
    yield ["a.log"], {"a.log": f"{at} GET /a 200 1 1ms"}
    yield ["a.log"], {"a.log": "".join(f"{at} GET {t} {s} {b} {d}\n" for t, s, b, d in [
        ("/a", "200", "1", "1ms"), ("/a", "600", "1", "1ms"), ("/a", "20", "1", "1ms"), ("/a", "2000", "1", "1ms"),
        ("/a", "200", "-1", "1ms"), ("/a", "200", "1", "1s"), ("/a", "200", "1", "ms"), ("/a", "200", "1", "1.5ms"),
        ("/a b", "200", "1", "1ms"), ("/a", "2x0", "1", "1ms"), ("/a", "099", "1", "1ms")])}
    yield ["a.log"], {"a.log": "".join(f"{at} GET {t} 500 1 7ms\n" for t in ["/b", "/a?x=1?y", "/Z", "/a-b", "/a.b", "/?q"])}
    for _ in range(4):
        lines = []
        for _ in range(rng.randrange(20, 80)):
            path = rng.choice(["/", "/a", "/b", "/a/b", "/c-1", "/c.1"]) + rng.choice(["", "", "?x=1", "?y=/a"])
            size = rng.choice(["0", "12", "-", "900"])
            lines.append(f"{at} GET {path} {rng.choice(['101', '200', '204', '301', '404', '503'])} {size} {rng.randrange(0, 999)}ms")
        yield ["a.log"], {"a.log": "\n".join(lines) + "\n"}
