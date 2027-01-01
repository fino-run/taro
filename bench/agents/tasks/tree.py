TEXT = """
Report how a directory's space is used.

`main DIR [DEPTH]` looks at every file under the directory DIR, at any depth. Names that start with `.` are skipped, and so is everything in a directory with such a name. There are no links.

First print a line for DIR and for each directory under it: two spaces for each level below DIR, then `NAME/ FILES files SIZE`, where FILES and SIZE count everything under it at any depth. The line for DIR shows it as `./`. Directories in the same place come in byte order of their names, each followed by those in it. With DEPTH, a whole number, leave out the lines of directories more than DEPTH levels below DIR; what they hold still counts.

Then print an empty line, and a line for each extension: `EXT FILES SIZE`, by size, largest first, then by extension in byte order. The extension is the name's last `.` and what follows it, or `(none)` if the name has no `.`. Upper and lower case differ.

SIZE is in bytes. Below 1024 it is shown as `N B`. From there it is in KiB with one decimal, rounded down, such as `1.9 KB`.

If DIR is not a directory, print only `not a directory: DIR` and exit with code 1.
"""
SAMPLE = (["proj"], {"proj/readme": "hi\n", "proj/src/main.c": "x" * 2000, "proj/src/lib/a.h": "y" * 30, "proj/.git/config": "z", "proj/docs/a.b.md": "m" * 5})


def solve(args, files):
    root, most = args[0].rstrip("/"), int(args[1]) if len(args) > 1 else 99
    inside = {p[len(root) + 1:]: len(t) for p, t in files.items() if p.startswith(root + "/")}
    if not inside:
        return f"not a directory: {args[0]}\n", 1
    show = lambda n: f"{n} B" if n < 1024 else f"{n * 10 // 1024 // 10}.{n * 10 // 1024 % 10} KB"
    dirs, kinds = {(): [0, 0]}, {}
    for p, size in inside.items():
        parts = p.split("/")
        for i, part in enumerate(parts):
            if part.startswith("."):
                break
            if i < len(parts) - 1:
                dirs.setdefault(tuple(parts[:i + 1]), [0, 0])
        else:
            name = parts[-1]
            row = [dirs[tuple(parts[:i])] for i in range(len(parts))] + [kinds.setdefault("." + name.rsplit(".", 1)[1] if "." in name else "(none)", [0, 0])]
            for r in row:
                r[0] += 1
                r[1] += size
    out = [f"{'  ' * len(d)}{d[-1] if d else '.'}/ {n} files {show(s)}" for d, (n, s) in sorted(dirs.items()) if len(d) <= most]
    out += [""] + [f"{k} {n} {show(s)}" for k, (n, s) in sorted(kinds.items(), key=lambda x: (-x[1][1], x[0]))]
    return "\n".join(out) + "\n", 0


def cases(rng):
    files = {"d/a.txt": "x" * 1023, "d/b.txt": "x", "d/c.TXT": "x" * 1024, "d/noext": "", "d/x.tar.gz": "x" * 1126, "d/end.": "abc", "d/e-1/f.txt": "1", "d/e/f/g/h.txt": "22", "d/e/.h/i.txt": "3",
             "d/E/.hidden": "4", "d/e.d/x": "55", "other": "q"}
    for args in (["d"], ["d", "0"], ["d", "1"], ["d", "2"], ["d/e"], ["d/e", "1"], ["other"], ["gone"], ["d/E"], ["d/"]):
        yield args, files
    for _ in range(3):
        f = {}
        for _ in range(25):
            path = "/".join(["r"] + [rng.choice(["a", "b", "B", "c1", ".x"]) for _ in range(rng.randrange(0, 4))])
            f[f"{path}/f{rng.randrange(99)}{rng.choice(['', '.md', '.c', '.H'])}"] = "k" * rng.choice([0, 7, 900, 1500, 5000])
        f["r/one"] = "1"
        yield ["r"] + rng.choice([[], ["1"]]), f
