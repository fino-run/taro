"""The command an agent runs, such as ./taro. Counts and records each call, then runs the real one.

Copied to the run's directory, which holds nothing else that an agent could learn from.
"""
import json
import os
import shutil
import subprocess
import sys
import time


def main(settings, args):
    log = settings["log"]
    calls = os.path.join(log, "calls.jsonl")
    made = sum(1 for _ in open(calls)) if os.path.exists(calls) else 0
    if made >= settings["limit"]:
        print(f"You have used your {settings['limit']} runs.", file=sys.stderr)
        return 75
    version = None
    if os.path.exists(settings["program"]):
        # Keep the program as it is now, once for each text it has had.
        text = open(settings["program"], "rb").read()
        kept = sorted(os.listdir(os.path.join(log, "versions")))
        version = next((v for v in reversed(kept) if open(os.path.join(log, "versions", v), "rb").read() == text), None)
        if not version:
            version = f"{len(kept) + 1:02}-{os.path.basename(settings['program'])}"
            shutil.copyfile(settings["program"], os.path.join(log, "versions", version))
    started = time.time()
    try:
        done = subprocess.run(settings["command"] + args, stdin=subprocess.DEVNULL, capture_output=True, timeout=settings["seconds"],
                              env={**os.environ, "PATH": settings["path"]})
        code, out, err = done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired as e:
        code, out, err = 124, e.stdout or b"", (e.stderr or b"") + f"\nStopped after {settings['seconds']} seconds.\n".encode()
    sys.stdout.buffer.write(out[:20000])
    sys.stdout.flush()
    sys.stderr.buffer.write(err[:20000])
    with open(calls, "a") as f:
        f.write(json.dumps({"at": round(started, 2), "args": args, "version": version, "code": code, "seconds": round(time.time() - started, 2),
                            "out": out[:4000].decode(errors="replace"), "err": err[:4000].decode(errors="replace")}) + "\n")
    return code
