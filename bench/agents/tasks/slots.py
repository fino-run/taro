import json

TEXT = """
Find when everybody is free.

`main FILE MINUTES [NAME...]` reads the JSON file FILE:

    {"from": "09:00", "to": "17:30",
     "busy": {"ana": [["09:30", "10:15"], ["13:00", "14:00"]], "bo": []}}

Times are `HH:MM` on one day. Each busy range runs from its first time up to its second. Ranges can overlap, touch, come in any order, and lie partly or wholly outside the day, which runs from `from` to `to`.

Print each range within the day in which everybody is free for at least MINUTES minutes, in order, as `HH:MM-HH:MM (N min)`, each as long as it can be. With NAMEs given, look at those people only. If there is no such range, print `none`.

If a NAME is not in `busy`, print `unknown: NAME` for the first such one and nothing else, and exit with code 1.
"""


def data(start, end, busy):
    return json.dumps({"from": start, "to": end, "busy": busy})


SAMPLE = (["day.json", "45"], {"day.json": data("09:00", "17:30", {"ana": [["13:00", "14:00"], ["09:30", "10:15"]], "bo": [["10:00", "12:30"]]}) + "\n"})


def solve(args, files):
    d = json.loads(files[args[0]])
    for n in args[2:]:
        if n not in d["busy"]:
            return f"unknown: {n}\n", 1
    mins = lambda t: int(t[:2]) * 60 + int(t[3:])
    show = lambda m: f"{m // 60:02}:{m % 60:02}"
    at, end, out = mins(d["from"]), mins(d["to"]), []
    ranges = sorted((mins(a), mins(b)) for n, rs in d["busy"].items() if not args[2:] or n in args[2:] for a, b in rs)
    for a, b in ranges + [(end, end)]:
        a = min(a, end)
        if a > at and a - at >= int(args[1]):
            out.append(f"{show(at)}-{show(a)} ({a - at} min)")
        at = max(at, b)
    return "".join(x + "\n" for x in out or ["none"]), 0


def cases(rng):
    busy = {"ana": [["08:00", "09:30"], ["16:45", "18:00"]], "bo": [["12:00", "13:00"], ["12:15", "12:30"]], "cy": [["13:00", "13:05"]], "di": []}
    f = {"d": data("09:00", "17:00", busy)}
    for extra in (["5"], ["5", "di"], ["60", "bo"], ["1", "cy", "bo"], ["500"], ["480", "di"], ["5", "ana", "eve", "fay"]):
        yield ["d"] + extra, f
    yield ["d", "1"], {"d": data("09:00", "10:00", {"a": [["08:00", "11:00"]]})}
    yield ["d", "30"], {"d": data("09:00", "10:00", {"a": [["05:00", "06:00"], ["10:30", "11:00"]]})}
    yield ["d", "30"], {"d": data("00:00", "23:59", {})}
    for _ in range(3):
        t = lambda m: f"{m // 60:02}:{m % 60:02}"
        b = {n: [[t(s), t(s + rng.randrange(5, 90))] for s in rng.sample(range(420, 1100), rng.randrange(0, 5))] for n in ("ana", "bo", "cy")}
        yield ["d", str(rng.choice([1, 15, 40]))] + rng.sample(["ana", "bo", "cy"], rng.randrange(0, 3)), {"d": data("08:30", "17:45", b)}
