#!/usr/bin/env python3
"""Measure how well coding agents write Taro. See README.md."""
import argparse
import concurrent.futures
import importlib.util
import itertools
import json
import math
import os
import random
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LIMIT, SECONDS = 20, 20

TARO = {
    "name": "Taro", "title": "Taro", "tool": "taro", "program": "main.taro", "command": ["lune", "run", os.path.join(ROOT, "cli.luau")],  # This checkout, which the docs describe.
    "docs": {"reference.md": os.path.join(ROOT, "docs", "reference.md")},
    "note": "Taro is a Lisp that compiles to strict-typed Luau. `reference.md` describes all of it: read it before writing Taro, "
            "and do not guess syntax from Fennel, Clojure or Luau. `./taro check main.taro` type-checks the program, and has to accept it too.",
}
LANGS = {
    "taro-guide": {
        **TARO, "title": "Taro with the guide", "docs": {**TARO["docs"], "guide.md": os.path.join(ROOT, "docs", "guide.md")},
        "note": "Taro is a Lisp that compiles to strict-typed Luau. `guide.md` is one page with the forms that most programs use: read it before writing Taro, "
                "and do not guess syntax from Fennel, Clojure or Luau. `reference.md` has the rest. It is long: look up the one section that you need with `grep` and `sed`. "
                "`./taro check main.taro` type-checks the program, and has to accept it too.",
    },
    "taro": TARO,
    "python": {"name": "Python", "title": "Python", "tool": "python", "program": "main.py", "command": [sys.executable, "-I", "-u"], "docs": {}, "note": "Use only the standard library."},
}

PROMPT = """Write one program in {name}. TASK.md says what it does.

Your directory is {dir}. Write the program there, in the one file {program}, and run it from there with `./{tool} {program} ARGUMENTS`. {note}

- Write the whole program before you run it for the first time. That first version is measured, and so is the last.
- You are done when the example in TASK.md gives the right output and you think that the program does all that TASK.md says. Hidden tests check every rule in it.
- Use only the files in your directory, and no command but `cd`, `ls`, `cat`, `grep`, `sed`, `diff`, `echo`, `printf` and `./{tool}`. Make and change files with your own tools for that, not with `>` or `sed -i`, which are refused. Leave files that you make there. You can run `./{tool}` {limit} times in all, for {seconds} seconds each.
- Work alone. Do not ask questions. At the end, answer with one line: `done`, or what is missing."""


def load(folder, names):
    tasks = {}
    for file in sorted(os.listdir(folder)):
        name = file[:-3]
        if file.endswith(".py") and (not names or name in names):
            spec = importlib.util.spec_from_file_location(name, os.path.join(folder, file))
            tasks[name] = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(tasks[name])
    missing = set(names or []) - set(tasks)
    if missing:
        sys.exit(f"no task {', '.join(sorted(missing))} in {folder}")
    return tasks


def write_files(folder, files):
    for path, text in files.items():
        path = os.path.join(folder, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", newline="\n") as f:
            f.write(text)


def task_text(task):
    args, files = task.SAMPLE
    out, code = task.solve(args, files)
    return (f"{task.TEXT.strip()}\n\n## Example\n\nIn this directory: {', '.join(f'`{f}`' for f in files)}. `main {shlex.join(args)}` prints this"
            f"{f' and exits with code {code}' if code else ''}:\n\n````text\n{out}````\n\nA correct run exits with code 0 where nothing else is said. Input is ASCII.\n")


def prepare(a):
    out = os.path.realpath(a.out)
    if os.path.exists(os.path.join(out, "attempts.jsonl")):
        sys.exit(f"{out} already holds a round")
    tasks = load(a.task_dir, a.tasks)
    os.makedirs(out, exist_ok=True)
    if any(LANGS[x]["tool"] == "taro" for x in a.langs):
        # `check` needs luau-analyze and Lune's types. An agent cannot install them, and a run without them says nothing.
        write_files(out, {"probe.taro": '(print (fs.isFile "x"))\n'})
        ok, output = check(os.path.join(out, "probe.taro"))
        if not ok:
            sys.exit(f"taro check does not work here:\n{output}")
    shutil.copyfile(os.path.join(HERE, "shim.py"), os.path.join(out, "shim.py"))
    attempts = []
    for n in range(1, a.attempts + 1):
        for name, task in tasks.items():
            for lang in a.langs:
                L, id = LANGS[lang], f"{name}-{lang}-{n}"
                work, log = os.path.join(out, "work", id), os.path.join(out, "logs", id)
                os.makedirs(os.path.join(log, "versions"))
                write_files(work, {**task.SAMPLE[1], "TASK.md": task_text(task)})
                for doc, source in L["docs"].items():
                    shutil.copyfile(source, os.path.join(work, doc))
                command = [shutil.which(L["command"][0]) or sys.exit(f"{L['command'][0]} is not on PATH")] + L["command"][1:]
                settings = {"log": log, "program": os.path.join(work, L["program"]), "command": command, "path": os.environ["PATH"], "limit": LIMIT, "seconds": SECONDS}
                tool = os.path.join(work, L["tool"])
                with open(tool, "w") as f:
                    f.write(f"#!{sys.executable} -I\nimport sys\nsys.path.insert(0, {out!r})\nimport shim\nsys.exit(shim.main({settings!r}, sys.argv[1:]))\n")
                os.chmod(tool, 0o755)
                prompt = PROMPT.format(name=L["name"], dir=work, program=L["program"], tool=L["tool"], note=L["note"], limit=LIMIT, seconds=SECONDS)
                write_files(work, {"PROMPT.md": prompt + "\n"})
                attempts.append({"id": id, "task": name, "lang": lang, "attempt": n, "dir": work, "prompt": prompt})
    random.Random(a.seed).shuffle(attempts)  # So that a slow or busy hour does not fall on one language.
    with open(os.path.join(out, "attempts.jsonl"), "w") as f:
        f.writelines(json.dumps(x) + "\n" for x in attempts)
    # The last commit that changed what an agent sees, whatever branch this is.
    taro = subprocess.run(["git", "-C", ROOT, "log", "-1", "--format=%H", "--", "src", "lib", "cli.luau", "docs/reference.md", "docs/guide.md"], capture_output=True, text=True).stdout.strip()
    with open(os.path.join(out, "round.json"), "w") as f:
        json.dump({"taro": taro, "model": a.model, "seed": a.seed, "task_dir": os.path.abspath(a.task_dir), "limit": LIMIT, "seconds": SECONDS}, f, indent=1)
    return attempts


def claude(attempt, model):
    """One agent, with none of this account's own settings, memory or servers, and no tool but these."""
    tool = "./" + LANGS[attempt["lang"]]["tool"]
    allowed = ["Read", "Write", "Edit"] + [f"Bash({c} *)" for c in ["cd", "ls", "cat", "grep", "sed", "diff", "echo", "printf", tool]] + [f"Bash({tool})", "Bash(ls)"]
    return ["claude", "-p", attempt["prompt"], "--output-format", "stream-json", "--verbose", "--no-session-persistence", "--restricted", "--safe-mode",
            "--strict-mcp-config", "--permission-mode", "dontAsk", "--tools", "Read,Write,Edit,Bash", "--allowed-tools", ",".join(allowed)] + (["--model", model] if model else [])


def run_agents(attempts, a):
    def one(x):
        command = [p.format(**x, model=a.model or "") for p in shlex.split(a.agent)] if a.agent else claude(x, a.model)
        with open(os.path.join(a.out, "logs", x["id"], "agent.jsonl"), "w") as f:
            try:
                code = subprocess.run(command, cwd=x["dir"], stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, timeout=a.minutes * 60).returncode
            except subprocess.TimeoutExpired:
                code = f"stopped after {a.minutes} minutes"
        print(f"{x['id']}: {code}", flush=True)
        return code
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
        codes = list(pool.map(one, attempts))
    if all(codes):
        sys.exit(f"every agent failed; see {a.out}/logs/*/agent.jsonl")


def test(program, lang, task, seed, name):
    """(cases passed, cases, the first failure)"""
    passed, failure, cases = 0, None, [task.SAMPLE] + list(task.cases(random.Random(f"{seed}:{name}")))
    command = LANGS[lang]["command"] + [program]
    for args, files in cases:
        want = task.solve(args, files)
        with tempfile.TemporaryDirectory() as folder:
            write_files(folder, files)
            # No task names a stream, so a program that prints its mistakes to standard error is right too. Then both go to one pipe, which keeps the order.
            for stderr in (subprocess.PIPE, subprocess.STDOUT):
                try:
                    done = subprocess.run(command + args, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr, timeout=SECONDS)
                    got = done.stdout.decode(errors="replace").replace("\r\n", "\n"), done.returncode
                    error = (done.stderr or b"").decode(errors="replace")[-600:]
                except subprocess.TimeoutExpired:
                    got, error = ("", "timeout"), ""
                # Newlines at the end do not count: a task cannot say how many without naming each language's print.
                right = (got[0].rstrip("\n"), got[1]) == (want[0].rstrip("\n"), want[1])
                if right or not error:
                    break
        if right:
            passed += 1
        elif not failure:
            failure = {"args": args, "files": files, "want": want, "got": [got[0][:3000], got[1]], "err": error}
    return passed, len(cases), failure


def check(program):
    done = subprocess.run(LANGS["taro"]["command"] + ["check", os.path.basename(program)], cwd=os.path.dirname(program), capture_output=True, text=True)
    return done.returncode == 0, (done.stdout + done.stderr)[:3000]


def read_agent(path, work):
    """Tokens, and the calls of a tool that name a path outside the agent's directory, from a transcript."""
    usage, outside, model, turns, whole = {}, [], None, 0, None
    names = ["/private" + work, work]  # A Mac's /var is a link to /private/var.
    for line in open(path, errors="replace") if os.path.exists(path) else []:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict) and m.get("type") == "result":
            whole = m.get("usage")  # The messages count their output only as far as it was when they began.
        m = m.get("message") if isinstance(m, dict) and m.get("type") == "assistant" else None
        if not isinstance(m, dict):
            continue
        model = m.get("model") or model
        usage[m.get("id")] = m.get("usage") or {}
        for part in m.get("content") or []:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                turns += 1
                text = part["input"].get("command") or part["input"].get("file_path") or json.dumps(part["input"])
                inside = text
                for name in names:
                    inside = inside.replace(name, ".")
                for word in inside.replace("'", " ").replace('"', " ").split():
                    if word.startswith(("/", "~", "..")) and not word.startswith("/dev/null") and os.path.sep in word and len(word) > 2:
                        outside.append(text[:300])
                        break
    total = lambda k: sum(u.get(k) or 0 for u in ([whole] if whole else usage.values()))
    return {"model": model, "tools": turns, "outside": outside, "output_tokens": total("output_tokens"),
            "input_tokens": total("input_tokens") + total("cache_creation_input_tokens") + total("cache_read_input_tokens")}


def score(a):
    settings = json.load(open(os.path.join(a.out, "round.json")))
    tasks = load(a.task_dir or settings["task_dir"], None)
    attempts = [json.loads(x) for x in open(os.path.join(a.out, "attempts.jsonl"))]

    def one(x):
        log, program = os.path.join(a.out, "logs", x["id"]), os.path.join(a.out, "work", x["id"], LANGS[x["lang"]]["program"])
        calls = [json.loads(c) for c in open(os.path.join(log, "calls.jsonl"))] if os.path.exists(os.path.join(log, "calls.jsonl")) else []
        versions = sorted(os.listdir(os.path.join(log, "versions")))
        row = {k: x[k] for k in ("id", "task", "lang", "attempt")}
        row.update(calls=len(calls), versions=len(versions), failed_calls=sum(1 for c in calls if c["code"]), **read_agent(os.path.join(log, "agent.jsonl"), x["dir"]))
        for when, path in (("first", os.path.join(log, "versions", versions[0]) if versions else program), ("final", program)):
            if not os.path.exists(path):
                row[when] = {"ok": False, "passed": 0, "cases": 0, "failure": "no program", "check": False}
                continue
            passed, cases, failure = test(os.path.abspath(path), x["lang"], tasks[x["task"]], settings["seed"], x["task"])
            row[when] = {"ok": passed == cases, "passed": passed, "cases": cases, "failure": failure}
            if LANGS[x["lang"]]["tool"] == "taro":
                with tempfile.TemporaryDirectory() as folder:
                    copy = shutil.copyfile(path, os.path.join(folder, "main.taro"))
                    row[when]["check"], row[when]["check_output"] = check(copy)
        return row
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        rows = sorted(pool.map(one, attempts), key=lambda r: r["id"])
    with open(os.path.join(a.out, "results.json"), "w") as f:
        json.dump({**settings, "rows": rows}, f, indent=1)
    text = report(settings, rows)
    with open(os.path.join(a.out, "report.md"), "w") as f:
        f.write(text)
    print(text)
    return rows


def wilson(k, n, z=1.96):
    mid, half = (k + z * z / 2) / (n + z * z), z * math.sqrt(k * (n - k) / n + z * z / 4) / (n + z * z)
    return f"{k} of {n} ({100 * (mid - half):.0f} to {100 * (mid + half):.0f}%)"


def spread(rows, value, one, other):
    """The difference in the mean of value, and the middle 95% of it when whole tasks are drawn again."""
    by = {}
    for r in rows:
        for side, test in ((0, one), (1, other)):
            if test(r):
                by.setdefault(r["task"], ([], []))[side].append(value(r))
    pairs = [p for p in by.values() if p[0] and p[1]]
    if not pairs:
        return "-"
    mean = lambda xs: sum(xs) / len(xs)
    diff = lambda ps: mean([v for p in ps for v in p[0]]) - mean([v for p in ps for v in p[1]])
    rng = random.Random(1)
    draws = sorted(diff(rng.choices(pairs, k=len(pairs))) for _ in range(4000))
    return f"{100 * diff(pairs):+.0f} points ({100 * draws[100]:+.0f} to {100 * draws[3899]:+.0f})"


def report(settings, rows):
    langs = [x for x in LANGS if any(r["lang"] == x for r in rows)]
    right = lambda when: lambda r: r[when]["ok"]
    both = lambda when: lambda r: r[when]["ok"] and r[when].get("check", True)
    median = lambda xs: f"{statistics.median(xs):g}"
    table = lambda head, body: "\n".join("| " + " | ".join(map(str, r)) + " |" for r in [head, ["---"] * len(head)] + body) + "\n"
    of = {x: [r for r in rows if r["lang"] == x] for x in langs}
    lines = [(t, [wilson(sum(map(f, of[x])), len(of[x])) for x in langs]) for t, f in
             (("First draft runs right", right("first")), ("Final runs right", right("final")))]
    checked = [x for x in langs if LANGS[x]["tool"] == "taro"]
    if checked:
        lines += [(t, [wilson(sum(map(f, of[x])), len(of[x])) if x in checked else "" for x in langs]) for t, f in
                  (("First draft runs right and passes `check`", both("first")), ("Final runs right and passes `check`", both("final")))]
    lines += [(t, [median([r[k] for r in of[x]]) for x in langs]) for t, k in
              (("Versions, median", "versions"), ("Commands, median", "calls"), ("Output tokens, median", "output_tokens"), ("Input tokens with cache, median", "input_tokens"))
              if any(r[k] for r in rows)]
    models = sorted({r["model"] for r in rows if r["model"]}) or [settings["model"] or "not recorded"]
    out = [f"Taro {settings['taro'][:7]}, model {', '.join(models)}, {len({r['task'] for r in rows})} tasks, {max(r['attempt'] for r in rows)} attempts each, {len(rows)} in all. "
           "Ranges are 95% Wilson intervals.\n", table(["", *[LANGS[x]["title"] for x in langs]], [[t, *c] for t, c in lines])]
    halves = lambda lang, value: spread(of[lang], value, lambda r: r["attempt"] % 2, lambda r: not r["attempt"] % 2)
    pairs, diffs = list(itertools.combinations(langs, 2)), []
    for when, name in (("first", "First draft runs right"), ("final", "Final runs right")):
        cells = [spread(rows, right(when), lambda r: r["lang"] == one, lambda r: r["lang"] == other) for one, other in pairs]
        diffs.append([name] + cells + [halves(x, right(when)) for x in langs])
    if checked:
        cells = [spread(rows, both("first"), lambda r: r["lang"] == one, lambda r: r["lang"] == other) if other in checked else "" for one, other in pairs]
        diffs.append(["First draft runs right and passes `check`"] + cells + [halves(x, both("first")) if x in checked else "" for x in langs])
    out += ["Differences, with the middle 95% when whole tasks are drawn again. A language against itself compares odd and even attempts.\n",
            table([""] + [f"{LANGS[one]['title']} less {LANGS[other]['title']}" for one, other in pairs] + [f"{LANGS[x]['title']} against itself" for x in langs], diffs)]
    cell = lambda rs, when: " ".join(("ok" if r[when]["ok"] else f"{r[when]['passed']}/{r[when]['cases']}") + ("" if r[when].get("check", True) else " (check fails)") for r in rs)
    out += [table(["Task"] + [f"{LANGS[x]['title']}, {w}" for x in langs for w in ("first", "final")],
                  [[t] + [cell([r for r in of[x] if r["task"] == t], w) for x in langs for w in ("first", "final")] for t in sorted({r["task"] for r in rows})])]
    outside = [f"- {r['id']}: `{o}`" for r in rows for o in r["outside"]]
    return "\n".join(out + (["Commands that name a path outside the agent's directory:\n", *outside, ""] if outside else []))


def paths(files):
    """The files and the directories that they are in."""
    return {"/".join(f.split("/")[:n + 1]) for f in files for n in range(f.count("/") + 1)}


def selftest(a):
    """Run the reference solutions, broken copies of them, and copies that print every second line to standard error, as if agents had written them."""
    for name, task in load(a.task_dir, a.tasks).items():
        for _, files in [task.SAMPLE, *task.cases(random.Random(f"{a.seed}:{name}"))]:
            if len({f.lower() for f in paths(files)}) < len(paths(files)):
                sys.exit(f"{name}: names that differ only in case, which are one file on a Mac: {sorted(files)}")
    with tempfile.TemporaryDirectory() as kept, tempfile.TemporaryDirectory() as out:
        a.out, a.langs, a.attempts = out, ["python"], 3
        for x in prepare(a):
            source = open(os.path.join(a.task_dir, x["task"] + ".py")).read()
            broken = "print('wrong')\n" if x["attempt"] == 2 else ""
            files = "class Files(dict):\n    def __missing__(self, p): return open(p, newline='').read()\n    def __contains__(self, p):\n        import os; return os.path.isfile(p)\n" \
                    "    def items(self):\n        import os; return [(p, self[p]) for d, _, n in os.walk('.') for p in [os.path.join(d, f)[2:] for f in n]]\n"
            write_files(x["dir"], {"main.py": source + files + broken + "import sys\nout, code = solve(sys.argv[1:], Files())\n"
                                             f"for n, line in enumerate(out.splitlines(True)):\n    (sys.stderr if n % 2 and {x['attempt'] == 3} else sys.stdout).write(line)\nsys.exit(code)\n"})
            subprocess.run(["./python", "main.py", *load(a.task_dir, [x["task"]])[x["task"]].SAMPLE[0]], cwd=x["dir"], capture_output=True)
        # Scored where it ran, then from a copy once that directory is gone, as `run` leaves a round.
        rows = score(a)
        shutil.copytree(out, kept, dirs_exist_ok=True)
        shutil.rmtree(os.path.join(out, "work"))
        a.out = kept
        bad = [r["id"] for r, again in zip(rows, score(a)) if r != again or r["final"]["ok"] != (r["attempt"] != 2) or r["calls"] != 1 or r["versions"] != 1]
    sys.exit(f"wrong score: {', '.join(bad)}" if bad else 0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    words = lambda s: s.split(",")
    for name in ("run", "prepare", "score", "selftest"):
        c = sub.add_parser(name)
        c.add_argument("--task-dir", default=None if name == "score" else os.path.join(HERE, "tasks"), help="a directory of tasks")
        if name in ("prepare", "score"):
            c.add_argument("out")
        if name != "score":
            c.add_argument("--tasks", type=words, help="names, separated by commas; all by default")
            c.add_argument("--seed", type=int, default=1, help="of the random hidden cases and the order of the attempts")
            c.add_argument("--model", help="as `claude --model` takes it")
        if name in ("run", "prepare"):
            c.add_argument("--langs", type=words, default=["taro", "python"], help=f"some of {', '.join(LANGS)}, separated by commas")
            c.add_argument("--attempts", type=int, default=2)
        if name == "run":
            c.add_argument("--jobs", type=int, default=4, help="agents at a time")
            c.add_argument("--minutes", type=int, default=20, help="for each agent")
            c.add_argument("--agent", help="a command to run in place of claude, with {prompt}, {dir}, {lang}, {task}, {id} and {model}")
    a = p.parse_args()
    if a.command == "prepare":
        print(f"{len(prepare(a))} attempts in {os.path.join(os.path.abspath(a.out), 'attempts.jsonl')}")
    elif a.command == "score":
        score(a)
    elif a.command == "selftest":
        selftest(a)
    else:
        # Outside the repository, so that an agent finds neither the tasks nor this project's instructions in a directory above its own.
        a.out = tempfile.mkdtemp(prefix="taro-agents-")
        run_agents(prepare(a), a)
        score(a)
        kept = os.path.join(ROOT, "bench", "out", "agents", time.strftime("%Y-%m-%d-%H%M%S"))
        shutil.copytree(a.out, kept)
        shutil.rmtree(a.out)
        print(f"Everything is in {kept}")


if __name__ == "__main__":
    main()
