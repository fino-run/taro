import json

TEXT = """
Show what changed between two JSON files.

`main OLD NEW` reads two JSON files, each with an object at the top. Compare them key by key, going into a value wherever both sides have an object there. Print a line for each difference:

- `+ PATH` for a key that only NEW has
- `- PATH` for a key that only OLD has
- `~ PATH: OLD -> NEW` for a key whose values differ, where at least one of the two is not an object

PATH is the keys from the top, joined with `.`. Two arrays are equal when they have the same length and equal items in the same order; objects inside them are equal when they have the same keys with equal values. A number, a string and a boolean are never equal to each other.

In a `~` line, show a string in double quotes, a number or a boolean as JSON writes it, an array as `[N items]`, and an object as `{N keys}`. Strings hold no quotes or escapes, and numbers are whole. The files hold no `null` and no empty arrays or objects.

Order the lines by PATH in byte order. If nothing differs, print `same`. Exit with code 1 when something differs, and 0 otherwise.
"""
SAMPLE = (["old.json", "new.json"], {
    "old.json": '{"name": "web", "port": 80, "tls": {"on": false, "cert": "a.pem"}, "hosts": ["a", "b"]}\n',
    "new.json": '{"name": "web", "port": "80", "tls": {"on": true}, "hosts": ["a", "b"], "log": {"level": "info"}}\n'})


def same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(map(same, a, b))
    return a == b


def show(v):
    return f"[{len(v)} items]" if isinstance(v, list) else f"{{{len(v)} keys}}" if isinstance(v, dict) else json.dumps(v)


def solve(args, files):
    out = []

    def walk(a, b, path):
        for k in a.keys() | b.keys():
            p = path + k
            if k not in a:
                out.append((p, f"+ {p}"))
            elif k not in b:
                out.append((p, f"- {p}"))
            elif isinstance(a[k], dict) and isinstance(b[k], dict):
                walk(a[k], b[k], p + ".")
            elif not same(a[k], b[k]):
                out.append((p, f"~ {p}: {show(a[k])} -> {show(b[k])}"))
    walk(json.loads(files[args[0]]), json.loads(files[args[1]]), "")
    return "".join(x + "\n" for _, x in sorted(out)) or "same\n", int(bool(out))


def cases(rng):
    pairs = [({"a": 1}, {"a": 1}), ({"a": [1, {"b": 2}]}, {"a": [1, {"b": 2}]}), ({"a": [1, {"b": 2}]}, {"a": [1, {"b": 3}]}),
             ({"a": [1, 2]}, {"a": [2, 1]}), ({"a": [1, 2]}, {"a": [1, 2, 3]}), ({"a": {"b": 1}}, {"a": [1]}), ({"a": [1, {"b": 2}]}, {"a": [1, {"b": 2, "c": 3}]}),
             ({"a": 1, "b": True, "c": "1"}, {"a": True, "b": "true", "c": 1}), ({"a": {"b": {"c": 1, "d": 2}}, "a-b": 1}, {"a": {"b": {"c": 2}}, "B": False}),
             ({"x": {"y": 1}}, {"x": "gone"}), ({"1": "a", "2": "b"}, {"1": "a", "3": "b"}), ({"n": -5, "m": 123456789}, {"n": 5, "m": 987654321}),
             ({"a": [[1, 2], [3]]}, {"a": [[1, 2], [3, 4]]})]
    for a, b in pairs:
        yield ["a", "b"], {"a": json.dumps(a), "b": json.dumps(b)}

    def make(d):
        return {k: make(d - 1) if d and rng.random() < .5 else rng.choice([1, 2, "x", "y", True, False, [1], [1, "z"]]) for k in rng.sample("abcdXY", 3)}
    for _ in range(3):
        yield ["a", "b"], {"a": json.dumps(make(2)), "b": json.dumps(make(2))}
