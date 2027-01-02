"""TEMPORARY (#311): finds what hangs on Windows. Runs each program with a hard limit."""

from pathlib import Path
import os
import subprocess
import sys
import textwrap
import time

import codegen

ROOT = codegen.ROOT
LIMIT = 60
failed = []


def kill_tree(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, 9)


def limited(label, args, directory, traced=True, expect=0):
    log = Path(directory) / "probe.log"
    env = dict(os.environ, TARO_TRACE="1") if traced else None
    started = time.monotonic()
    with log.open("wb") as out:
        process = subprocess.Popen(args, cwd=directory, stdout=out, stderr=subprocess.STDOUT, env=env,
                                   start_new_session=os.name != "nt")
        try:
            code = process.wait(LIMIT)
        except subprocess.TimeoutExpired:
            code = "TIMEOUT"
            kill_tree(process)
            process.wait(30)
    print(f"=== {label}: exit {code} after {time.monotonic() - started:.1f}s", flush=True)
    lines = log.read_text(errors="replace").splitlines()
    for line in lines[:150] + (["..."] + lines[-50:] if len(lines) > 200 else lines[150:]):
        print("  | " + line[:200], flush=True)
    if code != expect:
        failed.append(label)


def main():
    case = codegen.CodegenTests("test_mcp_over_older_http")
    case.setUp()
    limited("the test itself", [sys.executable, str(ROOT / "tests/codegen.py"), "-k", "test_mcp_over_older_http"], case.directory, traced=False)

    for events in [False, True]:
        url, seen = case.mcp_http_server([case.tool("echo")], modern=False, events=events)
        gone, _ = case.mcp_http_server([], modern=False, key="k")
        with_url = lambda body, limit: f"""
            (local mcp (require :@taro/mcp))
            (mcp.with-client {{:url "{url}" :timeout {limit}}}
              (fn [client] {body}))
        """
        programs = {
            "whole": f"""
                (local mcp (require :@taro/mcp))
                (fn try [url: string use: any]
                  (print (pcall mcp.with-client {{: url :timeout 3}} use)))
                (try "{url}"
                  (fn [client]
                    (print client.name (# (client.list-tools)))
                    (print (. (client.call-tool :echo {{:a 1}}) :text))
                    (print (. (client.call-tool :later) :text))
                    (client.call-tool :forget)
                    (print (. (client.call-tool :echo {{:a 2}}) :text))
                    (client.call-tool :sleep)))
                (try "{gone}" (fn [_] nil))
                (try "http://127.0.0.1:1/" (fn [_] nil))
            """,
            "second": with_url("""
                (print (pcall client.call-tool :own-error))
                (print (pcall client.call-tool :later {:wait 4000}))""", 0.5),
        }
        if not events:
            programs["sleep only"] = with_url("(client.call-tool :sleep)", 3)
            programs["sleep caught"] = with_url("(print (pcall client.call-tool :sleep))", 3)
            programs["closed port"] = f"""
                (local mcp (require :@taro/mcp))
                (print (pcall mcp.with-client {{:url "http://127.0.0.1:1/" :timeout 3}} (fn [_] nil)))
            """
        programs["raw yield"] = """
            (local task (require :@lune/task))
            (local here (coroutine.running))
            (task.spawn (fn [] (var n 0) (while (< n 100) (set n (+ n 1)) (task.wait 0.05)) (task.spawn here) nil))
            (coroutine.yield)
            (print :resumed)
        """
        for label, source in programs.items():
            seen.clear()
            (case.directory / "main.taro").write_text(textwrap.dedent(source), newline="\n")
            limited(f"{label}, events={events}", ["lune", "run", str(ROOT / "cli.luau"), "main.taro"], case.directory,
                    expect=1 if label == "sleep only" else 0)
            print("  server saw:", [method or http for http, method, _ in seen], flush=True)
    case.doCleanups()
    print("timed out or failed:", failed, flush=True)


main()
