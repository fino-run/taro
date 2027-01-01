import re

TEXT = """
Write a small version of `grep`.

`main [OPTION...] PATTERN [FILE...]` prints the lines of the FILEs that contain the text PATTERN. PATTERN is plain text, not a regular expression. Options can stand anywhere before `--`:

- `-i`: upper and lower case of ASCII letters are the same.
- `-v`: print the lines that do not contain it instead.
- `-n`: put the line's number in its file and a `:` before each line.
- `-c`: for each file print only the number of lines, not the lines. `-n` then has no effect.
- `-m N`, `-mN` or `--max=N`: take at most N lines from each file. N is a whole number, 0 or more.

Options without a value can be joined, as in `-in`, and `-m` can be the last of them, as in `-im2` or `-im 2`. After `--`, every argument is a PATTERN or a FILE. A `-` alone is not an option.

With two FILEs or more, put the file's name and a `:` before each line, and before the number. A newline at the end of a file ends its last line and does not start another.

Exit with code 0 if any line was taken and 1 if none was.

On a mistake print one line and nothing else, and exit with code 2. Check in this order:

- `bad option: ARG`, for the first argument, as it was given, that has an option that does not exist, or a value for N that is missing or wrong. When the value is an argument of its own, ARG is the one with the option.
- `usage: main [OPTION...] PATTERN FILE...`, without a PATTERN or a FILE
- `cannot read: FILE`, for the first FILE that does not exist
"""
A = "The cat\ncatalog\nDog\nno Cat here\n"
SAMPLE = (["-in", "cat", "a.txt", "b.txt", "-m2"], {"a.txt": A, "b.txt": "dog\ncat\n"})


def solve(args, files):
    flags, most, rest, todo = set(), None, [], list(args)
    while todo:
        arg = todo.pop(0)
        if arg == "--":
            rest += todo
            break
        if arg == "-" or not arg.startswith("-"):
            rest.append(arg)
            continue
        m = re.fullmatch(r"--max=([0-9]+)", arg) or re.fullmatch(r"-[ivnc]*m([0-9]+)", arg)
        if m:
            most = int(m[1])
        elif re.fullmatch(r"-[ivnc]*m", arg) and todo and re.fullmatch("[0-9]+", todo[0]):
            most = int(todo.pop(0))
        elif not re.fullmatch("-[ivnc]+", arg):
            return f"bad option: {arg}\n", 2
        if arg[1] != "-":
            flags |= set(re.match("-([ivnc]*)", arg)[1])
    if len(rest) < 2:
        return "usage: main [OPTION...] PATTERN FILE...\n", 2
    for f in rest[1:]:
        if f not in files:
            return f"cannot read: {f}\n", 2
    low = (lambda s: s.lower()) if "i" in flags else (lambda s: s)
    out, found = "", False
    for f in rest[1:]:
        lines = files[f].split("\n")
        if lines[-1] == "":
            lines.pop()
        hits = [(n, x) for n, x in enumerate(lines, 1) if (low(rest[0]) in low(x)) != ("v" in flags)][:most]
        found = found or bool(hits)
        name = f + ":" if len(rest) > 2 else ""
        out += f"{name}{len(hits)}\n" if "c" in flags else "".join(f"{name}{n}:{x}\n" if "n" in flags else f"{name}{x}\n" for n, x in hits)
    return out, 0 if found else 1


def cases(rng):
    files = {"a.txt": A, "b.txt": "dog\n\n-v %d+ [x]\ncat", "-z": "cat\n", "empty": ""}
    for line in ["cat a.txt", "-i CAT a.txt b.txt", "-v cat a.txt", "-c cat a.txt empty", "-nc cat a.txt", "-vn o a.txt b.txt", "-m 1 cat a.txt b.txt", "--max=0 cat a.txt", "-im1 cat a.txt",
                 "-im 2 cat a.txt", "cat a.txt -m", "cat a.txt -m x", "-mx cat a.txt", "-x cat a.txt", "--max cat a.txt", "--max=-1 cat a.txt", "-ix -q cat", "cat", "", "-- -v b.txt", "cat -- -z",
                 "- a.txt", "- b.txt", "cat a.txt none nope", "zebra a.txt", "%d+ b.txt", "[x] b.txt", "-v cat empty", "-nm1i cat a.txt", "-m2 -m1 cat a.txt", "-i -c -v o b.txt a.txt"]:
        yield line.split(), files
    yield ["", "b.txt"], files
