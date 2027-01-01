TEXT = """
Wrap text to a width.

`main FILE WIDTH` reads the file FILE and prints it again with lines of at most WIDTH characters. The text is ASCII. Lines in FILE can end in spaces, which do not count. There are three kinds of block:

- **A paragraph** is lines that follow each other and are not empty, not a list item and not code. Its lines are joined, and its words are spread over new lines, as many on each as fit, with one space between words.
- **A list item** starts with optional spaces, then `- `, then text. The lines after it that are not empty, not a list item and not code belong to it. Its first line keeps its spaces and its `- `, and its other lines start with spaces so that their text lines up with the text of the first.
- **Code** is a line that is exactly three backticks, and all lines up to and with the next such line, or to the end of the file. It is printed as it is, trailing spaces included.

A word that is longer than the room on a line stands alone on its line and is not broken. Words are separated by one or more spaces. A paragraph that starts with spaces loses them.

Put one empty line between two blocks, but none between two list items that had none between them in FILE. Print no empty line at the start or the end, whatever FILE has there. If FILE has no blocks, print nothing.
"""
SAMPLE = (["in.txt", "24"], {"in.txt": "The quick brown fox jumps\nover the lazy dog.\n\n- milk, eggs and a loaf of bread\n  - not the white one\n- tea\n\n\n```\nx  =  1;   y  =  2;   z  =  3;\n```\nEnd.\n"})


def solve(args, files):
    width, lines = int(args[1]), files[args[0]].split("\n")
    if lines[-1] == "":
        lines.pop()
    blocks, fresh, i = [], True, 0
    while i < len(lines):
        raw, line = lines[i], lines[i].rstrip(" ")
        text = line.lstrip(" ")
        if raw == "```":
            end = next((j for j in range(i + 1, len(lines)) if lines[j] == "```"), len(lines) - 1)
            blocks.append(["code", fresh, lines[i:end + 1]])
            i, fresh = end, True
        elif not line:
            fresh = True
        elif text.startswith("- "):
            blocks.append(["item", fresh, text[2:].split(), len(line) - len(text)])
            fresh = False
        elif fresh:
            blocks.append(["para", True, text.split(), 0])
            fresh = False
        else:
            blocks[-1][2] += text.split()
        i += 1
    out = []
    for n, b in enumerate(blocks):
        if n and not (b[0] == "item" == blocks[n - 1][0] and not b[1]):
            out.append("")
        if b[0] == "code":
            out += b[2]
            continue
        first = " " * b[3] + "- " if b[0] == "item" else ""
        pad, at = " " * len(first), first
        empty = True
        for w in b[2]:
            if not empty and len(at) + 1 + len(w) > width:
                out.append(at)
                at, empty = pad, True
            at += w if empty else " " + w
            empty = False
        out.append(at)
    return "".join(x + "\n" for x in out), 0


def cases(rng):
    for w, t in [("10", ""), ("10", "\n  \n\n"), ("5", "a bb ccc dddd eeeeeeeee f g\n"), ("10", "\n\n  lead   in  \ntrail   \n\n"), ("12", "para one\n- item a b c d e\nmore of it\n- two\n\n- three\npara? no\n\npara yes"),
                 ("20", "```\n- not an item   \n\n\n  x\n```\n```\nopen\n\n"), ("14", "text\n```\ncode\n```\n- a b c d e f g h\n    - deep item that wraps here\n    still deep\n"),
                 ("8", "- abcdefghij klm\n-not an item\n\n-- dash\n"), ("10", "1234567890 1234567890\n123456789 0 1\n"), ("1", "a b\n\n- c d\n"), ("30", "a\n\n\n\nb\n \n- c\n  \n- d\n- e\n")]:
        yield ["f", w], {"f": t}
    for _ in range(3):
        text = ""
        for _ in range(8):
            words = " ".join("x" * rng.randrange(1, 9) for _ in range(rng.randrange(1, 20)))
            text += rng.choice(["", "- ", "  - "]) + words[:50] + "\n" + words[50:] + rng.choice(["\n", "\n\n"])
        yield ["f", str(rng.choice([12, 20, 33]))], {"f": text}
