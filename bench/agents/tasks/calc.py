import re

TEXT = """
Evaluate lines of arithmetic.

`main FILE` reads the file FILE, one statement on each line: an expression such as `2 * (x + 1)`, or an assignment such as `x = 7`. Skip lines that hold only spaces.

- Numbers are whole, written in digits.
- Names are lowercase letters.
- The operators are `+`, `-`, `*`, `/` and `%`, with the usual precedence and grouping to the left. A `-` can also stand before a number, a name, a parenthesis or another `-`, and binds tighter than `*`.
- `/` rounds toward negative infinity, and `%` gives what is left, so that `a = (a / b) * b + a % b`. `-7 / 2` is -4 and `-7 % 2` is 1.
- Spaces can stand between any two tokens.

For an expression print its value. For an assignment print `NAME = VALUE`. For a line with an error print `line N: ` and the error, where N counts all lines from 1, and go on with the next line. An assignment with an error assigns nothing. The exit code is 0, also after errors. The errors are:

- `syntax error`, for anything that is not a statement as described
- `unknown name NAME`, for a name that no earlier line assigned
- `division by zero`, for `/` or `%`

A line with a syntax error anywhere reports that. Otherwise report the first of the other errors in order of evaluation, operands from left to right.
"""
SAMPLE = (["in.txt"], {"in.txt": "x = 7\n2 * (x + 1)\n\n-x / 2\ny + 1\n3 +\n"})


class Bad(Exception):
    pass


def evaluate(text, names):
    tokens = re.findall(r"\d+|[a-z]+|\S", text)
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else ""

    def take():
        nonlocal pos
        pos += 1
        return tokens[pos - 1]

    def atom():
        t = peek()
        if t == "-":
            take()
            return ("neg", atom())
        if t == "(":
            take()
            e = expr()
            if peek() != ")":
                raise Bad("syntax error")
            take()
            return e
        if re.fullmatch(r"[0-9]+|[a-z]+", t):
            return ("num", int(take())) if t[0].isdigit() else ("name", take())
        raise Bad("syntax error")

    def level(ops, below):
        e = below()
        while peek() and peek() in ops:
            e = (take(), e, below())
        return e

    def expr():
        return level("+-", lambda: level("*/%", atom))

    name = None
    if len(tokens) > 1 and tokens[1] == "=" and re.fullmatch("[a-z]+", tokens[0]):
        name, pos = tokens[0], 2
    tree = expr()
    if pos < len(tokens):
        raise Bad("syntax error")

    def run(e):
        if e[0] == "num":
            return e[1]
        if e[0] == "name":
            if e[1] not in names:
                raise Bad("unknown name " + e[1])
            return names[e[1]]
        if e[0] == "neg":
            return -run(e[1])
        a, b = run(e[1]), run(e[2])
        if e[0] in "/%" and b == 0:
            raise Bad("division by zero")
        return {"+": a + b, "-": a - b, "*": a * b}[e[0]] if e[0] in "+-*" else a // b if e[0] == "/" else a % b

    value = run(tree)
    if name:
        names[name] = value
        return f"{name} = {value}"
    return str(value)


def solve(args, files):
    names, out = {}, []
    for n, line in enumerate(files[args[0]].split("\n"), 1):
        if line.strip():
            try:
                out.append(evaluate(line, names))
            except Bad as e:
                out.append(f"line {n}: {e}")
    return "".join(x + "\n" for x in out), 0


def cases(rng):
    for text in ["1 + 2 * 3 - 4\n10 - 3 - 2\n100 / 7 / 2\n17 % 5 * 2\n", "--3\n-(2 + 3) * 2\n2 * -3\n2 - -3\n- - 4\n-7 / 2\n-7 % 2\n7 % -2\n0 * -1\n",
                 "a = b\na\nb = 1 / 0\nb\nb = 2\na = b = 3\nb == 2\n= 3\n", "1 2\nx y\n(1\n1)\n()\n2x\n1.5\nA\n$\n* 2\n1 +* 2\n",
                 "   \n\n  5  \n \n z=1\nz = z + 1\nz\n", "u + 1 / 0\n1 / 0 + u\n(u) * (v\n1 % 0\n", "((((1))))\n(1)(2)\nab = 12\nabc\n-ab\n"]:
        yield ["f"], {"f": text}

    def make(d):
        if d == 0 or rng.random() < .2:
            return rng.choice(["x", "y", str(rng.randrange(0, 20))])
        e = f"{make(d - 1)} {rng.choice('+-*/%')} {make(d - 1)}"
        return rng.choice([e, f"({e})", f"-({e})"])
    for _ in range(3):
        yield ["f"], {"f": "x = 3\ny = 0 - 5\n" + "".join(make(3) + "\n" for _ in range(15))}
