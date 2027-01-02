"""Checks of how the taro command runs a program and ends."""

from pathlib import Path
import http.server
import json
import re
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parent.parent
CLI = str(ROOT / "cli.luau")

# Prints "end of file", then what two pending threads print. A form that ends a program can follow.
PENDING = """(local t (require :@lune/task))
(var woke false)
(t.delay 0.05 (fn [] (while (not woke) (t.wait 0.01)) (print "later")))
(t.spawn (fn [] (t.wait 0.05) (print "spawned, woke") (set woke true)))
(print "end of file")
"""
PRINTED = ["end of file", "spawned, woke", "later"]
# Pending for longer than the timeout of a run, so a program that waits for it fails its test.
FOREVER = """(local t (require :@lune/task))
(t.delay 600 (fn [] (print "too late")))
"""


# A yield that nothing can resume, on line 2, between two prints.
STUCK = """(print 1)
(coroutine.yield 1)
(print 2)
"""
NOTHING = "nothing can resume this yield"
# The line of the first form of a program, in each way that modes runs one.
PLACES = {"file": ("main.taro", 1), "-e": ("-e", 1), "standard input": ("stdin", 1), "task": ("tasks.taro", 3)}
# A module that keeps the threads that wait in it, so that only the module refers to them.
CHANNEL = """(local waiting [])
(fn wait [] (table.insert waiting (coroutine.running)) (coroutine.yield))
{: wait : waiting}
"""


def free_port():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


def waits():
    """Forms that wait with task, process and net, and print what they got."""
    port = free_port()
    return f"""(local t (require :@lune/task))
(t.wait 0.05)
(print "waited")
(print (. (process.exec "lune" ["--version"]) :ok))
(local server (net.serve {port} (fn [_] "served")))
(print (. (net.request "http://127.0.0.1:{port}/") :body))
(server.stop)
(var woke false)
(t.spawn (fn [] (t.wait 0.05) (set woke true)))
(while (not woke) (t.wait 0.01))
(print "done")
"""


WAITED = ["waited", "true", "served", "done"]


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Resolved, so that Windows gives the long form of the path, not RUNNER~1.
        self.directory = Path(temp.name).resolve()

    def write(self, name, source):
        (self.directory / name).write_bytes(source.encode())
        return name

    def lune(self, *args, input=None):
        return subprocess.run(["lune", "run", *args], cwd=self.directory, text=True,
                              capture_output=True, input=input, timeout=120)

    def taro(self, *args, input=None):
        return self.lune(CLI, *args, input=input)

    def run_mode(self, mode, program):
        """Runs a program in one of the ways that taro runs one."""
        if mode == "file":
            return self.taro(self.write("main.taro", program))
        if mode == "-e":
            return self.taro("-e", program)
        if mode == "standard input":
            return self.taro("-", input=program)
        self.write("tasks.taro", f'; tasks.taro\n(task :go "Go"\n{program}\nnil)\n')
        return self.taro("task", "--quiet", "go")

    def modes(self, program):
        """Runs a program in each way that taro runs one."""
        for mode in ["file", "-e", "standard input", "task"]:
            yield mode, self.run_mode(mode, program)

    def test_pending_work_runs(self):
        for mode, result in self.modes(PENDING):
            with self.subTest(mode=mode):
                self.assertEqual(result.stdout.splitlines(), PRINTED)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.returncode, 0)

    def test_value_is_printed_when_the_code_has_run(self):
        program = '(local t (require :@lune/task))\n(t.delay 0.05 (fn [] (print "later")))\n[1 2]'
        result = self.taro("-o", "-e", program)
        self.assertEqual(result.stdout.splitlines(), ["1", "2", "later"])
        self.assertEqual(result.returncode, 0)

    def test_pending_work_of_the_tasks_file_and_of_a_dependency(self):
        self.write("tasks.taro", """; tasks.taro
(local t (require :@lune/task))
(var ran false)
(var printed false)
(t.spawn (fn [] (while (not printed) (t.wait 0.01)) (print "from the file")))
(task :first "First"
  (t.spawn (fn [] (while (not ran) (t.wait 0.01)) (print "from first") (set printed true)))
  nil)
(task :second {:depends [:first]} "Second" (print "second") (set ran true))
""")
        result = self.taro("task", "--quiet", "second")
        self.assertEqual(result.stdout.splitlines(), ["second", "from first", "from the file"])
        self.assertEqual(result.returncode, 0)

    def test_process_exit_ends_at_once(self):
        for form in ["(process.exit 3)", "(t.delay 0.05 (fn [] (process.exit 3)))\nnil"]:
            for mode, result in self.modes(FOREVER + form):
                with self.subTest(form=form, mode=mode):
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.returncode, 3)

    def test_error_of_the_program_ends_at_once(self):
        # Before and after the program has waited.
        for form in ['(error "boom")', '(t.wait 0.05)\n(error "boom")']:
            line = 2 + len(form.splitlines())
            for mode, result in self.modes(FOREVER + form):
                with self.subTest(form=form, mode=mode):
                    # In a task, the program starts on the third line of tasks.taro.
                    place = {"file": f"main.taro:{line}:", "-e": f"-e:{line}:",
                             "standard input": f"stdin:{line}:", "task": f"tasks.taro:{line + 2}:"}[mode]
                    self.assertIn(place, result.stderr)
                    self.assertIn("boom", result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.returncode, 1)

    def test_error_in_a_thread_is_as_under_lune(self):
        for thread in ['(t.spawn (fn [] (error "boom")))',
                       '(t.defer (fn [] (error "boom")))',
                       '(t.delay 0.05 (fn [] (error "boom")))',
                       '(t.spawn (fn [] (t.wait 0.05) (error "boom")))']:
            program = f"""(local t (require :@lune/task))
{thread}
(t.delay 0.2 (fn [] (print "still runs")))
(print "end of file")
"""
            self.write("built.taro", program)
            self.assertEqual(self.taro("build", "built.taro", "-o", "built.luau").returncode, 0)
            built = self.lune("built.luau")
            self.assertEqual(built.returncode, 1)
            self.assertIn("boom", built.stderr)
            for mode, result in self.modes(program):
                with self.subTest(thread=thread, mode=mode):
                    self.assertEqual(result.stdout.splitlines(), built.stdout.splitlines())
                    self.assertIn("boom", result.stderr)
                    self.assertEqual(result.returncode, built.returncode)

    def test_server_answers(self):
        self.write("server.taro", """(var server nil)
(set server (net.serve (assert (tonumber ...))
  (fn [request]
    (when (= request.path "/stop")
      (server.stop))
    (.. "hello " request.path))))
""")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        with open(self.directory / "output", "w+") as output:
            server = subprocess.Popen(["lune", "run", CLI, "server.taro", str(port)],
                                      cwd=self.directory, stdout=output, stderr=output)
            try:
                # Not through a proxy that the environment names.
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

                def get(path):
                    deadline = time.monotonic() + 60
                    while True:
                        try:
                            with opener.open(f"http://127.0.0.1:{port}{path}", timeout=30) as reply:
                                return reply.read().decode()
                        except (urllib.error.URLError, ConnectionError):
                            if server.poll() is not None or time.monotonic() > deadline:
                                output.seek(0)
                                self.fail(f"no reply, exit code {server.poll()}: {output.read()}")
                            time.sleep(0.05)

                self.assertEqual(get("/first"), "hello /first")
                self.assertEqual(get("/stop"), "hello /stop")
                self.assertEqual(server.wait(timeout=60), 0)
            finally:
                if server.poll() is None:
                    server.kill()
                    server.wait()

    def late_server(self):
        """An MCP server over HTTP that holds each call of a tool until the test releases it."""
        asked, release = threading.Event(), threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(handler):
                message = json.loads(handler.rfile.read(int(handler.headers["content-length"])))
                if message["method"] == "server/discover":
                    result = {"resultType": "complete", "supportedVersions": ["2026-07-28"], "capabilities": {}}
                else:
                    asked.set()
                    release.wait(600)
                    result = {"content": [{"type": "text", "text": "late"}]}
                body = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}).encode()
                try:
                    handler.send_response(200)
                    handler.send_header("Content-Type", "application/json")
                    handler.send_header("Content-Length", str(len(body)))
                    handler.end_headers()
                    handler.wfile.write(body)
                except ConnectionError:
                    pass  # The program has ended.

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        # Cleanups run from the last one.
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(release.set)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/mcp"
        program = f"""(local mcp (require :@taro/mcp))
(fn use [f: any] (mcp.with-client {{:url "{url}" :timeout 3}} f))
"""
        return program, asked, release

    def test_timeout_that_is_not_caught_ends_at_once(self):
        for mode in ["file", "task"]:
            with self.subTest(mode=mode):
                # A server for each run, so that each has to have called the tool itself.
                program, asked, release = self.late_server()
                result = self.run_mode(mode, program + '(use (fn [client] (client.call-tool :late)))')
                self.assertTrue(asked.is_set())
                # The server has not answered, and does not until the test ends.
                self.assertFalse(release.is_set())
                self.assertIn("did not answer in 3 seconds", result.stderr)
                self.assertEqual(result.returncode, 1)

    def test_caught_timeout_is_reported_before_the_server_answers(self):
        program, asked, release = self.late_server()
        self.write("late.taro", program + """(use (fn [client] (print (pcall client.call-tool :late))))
(print "end of file")
""")
        with open(self.directory / "errors", "w+") as errors:
            child = subprocess.Popen(["lune", "run", CLI, "late.taro"], cwd=self.directory, text=True,
                                     stdout=subprocess.PIPE, stderr=errors)
            # Ends the reads below if the lines do not come.
            watchdog = threading.Timer(120, child.kill)
            watchdog.start()
            try:
                self.assertIn("did not answer in 3 seconds", child.stdout.readline())
                self.assertEqual(child.stdout.readline(), "end of file\n")
                # The tool call timed out, not the request before it.
                self.assertTrue(asked.is_set())
                # The request that timed out is still pending.
                with self.assertRaises(subprocess.TimeoutExpired):
                    child.wait(timeout=1)
                release.set()
                self.assertEqual(child.wait(timeout=60), 0)
            finally:
                watchdog.cancel()
                child.kill()
                child.wait()
                child.stdout.close()

    def test_process_exit_after_a_caught_timeout_ends_at_once(self):
        program, asked, release = self.late_server()
        self.write("late.taro", program + """(use (fn [client] (print (pcall client.call-tool :late))))
(process.exit 3)
""")
        result = self.taro("late.taro")
        self.assertTrue(asked.is_set())
        self.assertFalse(release.is_set())
        self.assertIn("did not answer in 3 seconds", result.stdout)
        self.assertEqual(result.returncode, 3)

    def assert_stuck(self, result, mode, line, column=None):
        """The result of a run that ended at a yield on a line of the program."""
        name, first = PLACES[mode]
        column = r"\d+" if column is None else column
        self.assertRegex(result.stderr, rf"{re.escape(name)}:{first + line - 1}:{column}: {NOTHING}")
        self.assertEqual(result.returncode, 1)

    def test_yield_that_nothing_can_resume_is_an_error(self):
        # With a timer pending, which does not refer to the thread, it is an error at once.
        for before in ["", FOREVER]:
            lines = len(before.splitlines())
            for mode, result in self.modes(before + STUCK):
                with self.subTest(mode=mode, before=before):
                    self.assert_stuck(result, mode, lines + 2, 1)
                    self.assertEqual(result.stdout.splitlines(), ["1"])

    def test_waits_are_not_stuck(self):
        for mode in PLACES:
            with self.subTest(mode=mode):
                result = self.run_mode(mode, waits())
                self.assertEqual(result.stdout.splitlines(), WAITED)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.returncode, 0)

    def test_timer_resumes_a_thread_that_the_program_holds(self):
        program = """(local t (require :@lune/task))
(local held [])
(t.delay 0.3 (fn [] (t.spawn (. held 1) "woke")))
(table.insert held (coroutine.running))
(print (coroutine.yield))
"""
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual(result.stdout.splitlines(), ["woke"])
                self.assertEqual(result.returncode, 0)

    def test_thread_that_the_program_holds_is_stuck_when_nothing_is_pending(self):
        self.write("chan.taro", CHANNEL)
        programs = {
            "a module": ("(local chan (require :./chan))\n(chan.wait)", "chan.taro:2:"),
            "a function of the file": ("(local held [])\n"
                                       "(fn wait [] (table.insert held (coroutine.running)) (coroutine.yield))\n(wait)", None),
        }
        for holder, (program, place) in programs.items():
            for mode, result in self.modes(program):
                with self.subTest(holder=holder, mode=mode):
                    if place:
                        self.assertIn(place, result.stderr)
                        self.assertIn(NOTHING, result.stderr)
                        self.assertEqual(result.returncode, 1)
                    else:
                        self.assert_stuck(result, mode, 2)

    def test_thread_is_stuck_once_the_work_that_refers_to_it_is_done(self):
        program = """(local t (require :@lune/task))
(local me (coroutine.running))
(t.delay 0.3 (fn [] (print (type me))))
(coroutine.yield)
"""
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual(result.stdout.splitlines(), ["thread"])
                self.assert_stuck(result, mode, 4, 1)

    def test_thread_that_other_code_cancels_ends_the_program_quietly(self):
        program = """(local t (require :@lune/task))
(local me (coroutine.running))
(t.delay 0.1 (fn [] (t.cancel me) (print "cancelled")))
(coroutine.yield)
(print "not reached")
"""
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual(result.stdout.splitlines(), ["cancelled"])
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.returncode, 0)

    def test_stuck_task_stops_the_tasks_after_it(self):
        self.write("tasks.taro", """; tasks.taro
(task :first "First"
  (coroutine.yield))
(task :second {:depends [:first]} "Second" (print "second"))
""")
        result = self.taro("task", "second")
        self.assertIn(f"task first: tasks.taro:3:3: {NOTHING}", result.stderr)
        self.assertNotIn("second", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_stuck_test_fails_and_the_others_run(self):
        self.write("chan.taro", CHANNEL)
        self.write("stuck.taro", "(coroutine.yield)\n{}\n")
        port = free_port()
        self.write("a_test.taro", f"""(import-macros :@taro/test)
(local t (require :@lune/task))
(local held [])
(deftest waits
  (t.wait 0.05)
  (assert-is (. (process.exec "lune" ["--version"]) :ok))
  (local server (net.serve {port} (fn [_] "served")))
  (assert-eq "served" (. (net.request "http://127.0.0.1:{port}/") :body))
  (server.stop))
(deftest resumed
  (local me (coroutine.running))
  (t.delay 0.2 (fn [] (t.spawn me "woke")))
  (assert-eq "woke" (coroutine.yield)))
(deftest held-by-the-file
  (table.insert held (coroutine.running))
  (coroutine.yield))
(deftest stuck (testing "inside" (coroutine.yield)))
(deftest fails (assert-eq 1 2))
(deftest timer-pending (t.delay 600 (fn [] nil)) (coroutine.yield))
(deftest cancelled
  (local me (coroutine.running))
  (t.delay 0.1 (fn [] (t.cancel me)))
  (coroutine.yield))
(deftest passes (assert-eq 1 1))
""")
        for name in ["b_test.taro", "c_test.taro"]:
            self.write(name, "(require :./stuck)\n")
        self.write("d_test.taro", """(import-macros :@taro/test)
(local chan (require :./chan))
(deftest held-by-a-module (chan.wait))
""")
        result = self.taro("test")
        for name, line in [("held-by-the-file", 16), ("stuck", 17), ("timer-pending", 19)]:
            self.assertRegex(result.stdout, rf"FAIL {name}\n  a_test\.taro:{line}:\d+: {NOTHING}\n")
        # Without the description of the testing form that the stuck test did not leave.
        self.assertRegex(result.stdout, r"FAIL fails\n  a_test\.taro:18:\d+: 2: expected 1, got 2\n")
        self.assertIn("FAIL cancelled\n  cancelled before it ended\n", result.stdout)
        # The module that did not finish loading is not a require cycle for the next file.
        for name in ["b_test.taro", "c_test.taro"]:
            self.assertRegex(result.stdout, rf"ERROR {name}\n  stuck\.taro:1:1: {NOTHING}\n")
        self.assertRegex(result.stdout, rf"FAIL held-by-a-module\n  chan\.taro:2:\d+: {NOTHING}\n")
        self.assertIn("9 tests, 3 passed, 6 failed, 2 files did not load", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_stuck_call_of_a_test_made_from_types(self):
        self.write("stuck.taro", "(coroutine.yield)\n{}\n")
        for name in ["a.taro", "b.taro"]:
            self.write(name, "(require :./stuck)\n{}\n")
        self.write("c.taro", """(fn endless [n: number] -> number
  (while true (coroutine.yield))
  n)
(fn fine [n: number] -> number n)
(fn yields [n: number] -> number
  (coroutine.yield)
  n)
{: endless : fine : yields}
""")
        result = self.taro("test", "--auto", "a.taro", "b.taro", "c.taro")
        for name in ["a.taro", "b.taro"]:
            self.assertRegex(result.stdout, rf"ERROR {name}\n  stuck\.taro:1:1: {NOTHING}\n")
        for name, line in [("endless", 2), ("yields", 6)]:
            self.assertRegex(result.stdout, rf"FAIL c\.taro: \({name} [^)]*\)\n  c\.taro:{line}:\d+: {NOTHING}\n")
        self.assertIn("3 functions, 1 passed, 2 failed, 0 skipped, 2 did not load", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_stuck_repl_entry_fails_and_the_session_goes_on(self):
        self.write("stuck.taro", "(coroutine.yield)\n{}\n")
        self.write("module.taro", "{:value \"kept\"}\n")
        entries = ['(local x "before")', "(coroutine.yield)", "(require :./stuck)", "(require :./stuck)",
                   "(local module (require :./module))", '(fs.writeFile "module.taro" "(coroutine.yield)\\n{}")',
                   ",reload ./module", "(print x module.value)"]
        entries += waits().splitlines()
        entries += ["(local me (coroutine.running))",
                    '(do (local me (coroutine.running)) (t.delay 0.2 (fn [] (t.spawn me "woke"))) (print (coroutine.yield)))',
                    '(print "last")']
        result = self.taro("repl", input="\n".join(entries) + "\n")
        printed = [line for line in re.split(r"(?:taro> |  \.\.\. |\n)+", result.stdout) if line]
        for line in ["before kept", *WAITED, "woke", "last"]:
            self.assertIn(line, printed)
        self.assertEqual(re.findall(rf"^(.*?):\d+:\d+: {NOTHING}$", result.stderr, re.MULTILINE),
                         ["repl", "stuck.taro", "stuck.taro", "module.taro"])
        self.assertNotIn("cycle", result.stderr)
        self.assertEqual(result.returncode, 0)

    def test_stuck_request_of_an_editor(self):
        port = free_port()
        codes = [
            "(print 1)\n(coroutine.yield)",
            "(local t (require :@lune/task))",
            '(do (t.wait 0.05) (local server (net.serve %d (fn [_] "served")))'
            ' (local body (. (net.request "http://127.0.0.1:%d/") :body)) (server.stop)'
            ' [body (. (process.exec "lune" ["--version"]) :ok)])' % (port, port),
        ]
        requests = "".join(json.dumps({"id": at, "op": "eval", "code": code}) + "\n" for at, code in enumerate(codes))
        result = self.taro("repl", "--json", input=requests)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(replies[0]["error"], {"message": NOTHING, "file": "repl", "line": 2, "column": 1})
        self.assertEqual(replies[0]["out"], "1\n")
        self.assertEqual(len(replies), 3)
        self.assertIn("served", replies[2]["values"][0])
        self.assertIn("true", replies[2]["values"][0])
        self.assertEqual(result.returncode, 0)

    def test_thread_kept_in_the_globals_ends_as_lune_ends_it(self):
        programs = {
            "in _G": "(tset _G :keep (coroutine.running))",
            "in a closure": "(tset _G :keep (do (local me (coroutine.running)) (fn [] me)))",
            "by a loaded chunk": '(local luau (require :@lune/luau))\n'
                                 '((luau.load "local t = ... _G.list = {t}") (coroutine.running))',
            "in a global of a loaded chunk": '(local luau (require :@lune/luau))\n'
                                             '((luau.load "kept = ...") (coroutine.running))',
            "in getfenv": "(tset (getfenv 0) :keep (coroutine.running))",
        }
        for name, keeps in programs.items():
            program = f'{keeps}\n(print "before")\n(coroutine.yield)\n'
            for mode, result in self.modes(program):
                with self.subTest(name, mode=mode):
                    self.assertEqual(result.stdout.splitlines(), ["before"])
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.returncode, 0)

    def test_nothing_is_reported_after_an_exit(self):
        # One thread keeps Lune busy, so that the exit and the watcher are due in the same turn.
        busy = """(local lt (require :@lune/task))
(local luau (require :@lune/luau))
(lt.delay 0.001 (fn [] (local start (os.clock)) (while (< (os.clock) (+ start 0.1)))))
"""
        native = "(luau.load \"require('@lune/process').exit(3)\")"
        programs = {
            "at the top level": ("(lt.wait 0.005)\n(process.exit 3)", 3, ""),
            "by a loaded chunk": (f"(lt.wait 0.005)\n({native})", 3, ""),
            "by an error": ('(lt.wait 0.005)\n(error "boom" 0)', 1, "boom\n"),
            "beside a yield": ("(lt.delay 0.005 (fn [] (process.exit 3)))\n(coroutine.yield)", 3, ""),
            "by a loaded chunk beside a yield": (f"(lt.delay 0.005 {native})\n(coroutine.yield)", 3, ""),
        }
        for name, (ending, code, errors) in programs.items():
            for mode, result in self.modes(busy + ending + "\n"):
                with self.subTest(name, mode=mode):
                    self.assertEqual((result.returncode, result.stdout), (code, ""))
                    self.assertEqual(result.stderr.replace("task: go\n", "").replace("task go: ", ""), errors)
        self.write("exit_test.taro", "(import-macros :@taro/test)\n" + busy + "(deftest goes (lt.wait 0.005) (process.exit 3))\n")
        entry = "(local lt (require :@lune/task))\n(do (lt.wait 0.005) (process.exit 3))\n"
        for mode, result in [("test", self.taro("test", "exit_test.taro")),
                             ("repl", self.taro("repl", input=entry))]:
            with self.subTest(mode):
                self.assertEqual((result.returncode, result.stderr), (3, ""))

    def test_process_is_read_only_as_in_lune(self):
        for write in ['(tset process :exit (fn [_] nil))', '(rawset process :exit nil)',
                      '(tset process :added 1)', '(tset process.args 1 "x")']:
            for mode, result in self.modes(f'{write}\n(error "boom" 0)\n'):
                with self.subTest(write, mode=mode):
                    self.assertEqual((result.returncode, result.stdout), (1, ""))
                    self.assertIn("readonly table", result.stderr)
        program = """(tset process.env :TARO_ADDED "1")
(print (table.isfrozen process) (= nil (getmetatable process)) process.env.TARO_ADDED)
"""
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual((result.returncode, result.stdout.split()), (0, ["true", "true", "1"]))

    def test_thread_kept_by_userdata_in_the_globals_ends_as_lune_ends_it(self):
        program = """(local proxy (newproxy true))
(tset (getmetatable proxy) :thread (coroutine.running))
(tset _G :proxy proxy)
(print "before")
(coroutine.yield)
"""
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "before\n", ""))

    def test_thread_that_nothing_keeps_is_stuck_beside_a_table_in_the_globals(self):
        program = '(tset _G :config {:a 1})\n(coroutine.yield)\n'
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assert_stuck(result, mode, 2)

    def test_globals_are_the_same_for_a_loaded_chunk(self):
        program = """(local luau (require :@lune/luau))
(tset _G :tag 42)
(print ((luau.load "return _G.tag")))
((luau.load "_G.other = 7"))
(var found 0)
(each [_ _ (pairs _G)] (set found (+ found 1)))
(print (rawget _G :other) found)
"""
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual(result.stdout.splitlines(), ["42", "7 2"])
                self.assertEqual(result.returncode, 0)

    def test_globals_after_a_repl_reset(self):
        self.write("peek.taro", "(print (. _G :x))\n{}\n")
        entries = ["(tset _G :x 1)", ",reset", "(tset _G :x 2)", "(require :./peek)"]
        result = self.taro("repl", input="\n".join(entries) + "\n")
        self.assertIn("2", re.split(r"(?:taro> |\n)+", result.stdout))
        self.assertNotIn("nil\ntaro> \n", result.stdout[result.stdout.rfind("taro> "):])
        self.assertEqual(result.returncode, 0)

    def test_modules_share_the_globals_of_the_program(self):
        self.write("other.taro", '(print (. _G :x))\n(tset _G :y "back")\n{}\n')
        program = '(tset _G :x "there")\n(require :./other)\n(print (. _G :y))\n'
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual(result.stdout.splitlines(), ["there", "back"])
                self.assertEqual(result.returncode, 0)

    def test_thread_is_stuck_while_the_last_test_file_loads(self):
        self.write("chan.taro", CHANNEL)
        tests = {"a call": "", "a test that refers to the module": "(import-macros :@taro/test)\n(deftest never (chan.wait))\n"}
        for name, before in tests.items():
            with self.subTest(name):
                self.write("a_test.taro", f"(local chan (require :./chan))\n{before}(chan.wait)\n")
                result = self.taro("test", "a_test.taro")
                self.assertRegex(result.stdout, rf"ERROR a_test\.taro\n  chan\.taro:2:\d+: {NOTHING}\n")
                self.assertIn("0 tests, 0 passed, 0 failed, 1 file did not load", result.stdout)
                self.assertEqual(result.returncode, 1)

    def test_cancelled_thread_that_is_soon_garbage_is_not_stuck(self):
        program = """(local t (require :@lune/task))
(local me (coroutine.running))
(t.defer (fn [] (t.cancel me)))
(t.defer (fn [] (for [i 1 2000000] (local v {})) (print "cancelled")))
(coroutine.yield)
"""
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual(result.stdout.splitlines(), ["cancelled"])
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.returncode, 0)

    def test_abandoned_entry_keeps_the_module_that_another_thread_loads(self):
        self.write("slow.taro", """(local t (require :@lune/task))
(print "loading slow")
(while (not (. _G :go)) (t.wait 0.01))
(tset _G :loaded true)
{}
""")
        entries = ["(local t (require :@lune/task))",
                   "(do (t.defer (fn [] (require :./slow))) (coroutine.yield))",
                   "(require :./slow)",
                   "(do (tset _G :go true) (while (not (. _G :loaded)) (t.wait 0.01)) (t.wait 0.05)"
                   " (print (type (require :./slow))))"]
        result = self.taro("repl", input="\n".join(entries) + "\n")
        self.assertEqual(result.stdout.count("loading slow"), 1)
        self.assertIn("require cycle through slow.taro", result.stderr)
        self.assertIn("table", result.stdout)
        self.assertEqual(result.returncode, 0)

    def test_module_loading_in_a_coroutine_of_an_abandoned_entry_can_be_required_again(self):
        self.write("stuck.taro", "(coroutine.yield)\n{}\n")
        load = "(coroutine.resume (coroutine.create (fn [] (require :./stuck))))"
        entries = ["(local t (require :@lune/task))",
                   f"(do {load} (coroutine.yield))",
                   "(require :./stuck)",
                   f"(do (local me (coroutine.running)) {load} (t.defer (fn [] (t.cancel me))) (coroutine.yield))",
                   "(require :./stuck)"]
        result = self.taro("repl", input="\n".join(entries) + "\n")
        self.assertEqual(re.findall(rf"^(.*?):\d+:\d+: {NOTHING}$", result.stderr, re.MULTILINE),
                         ["repl", "stuck.taro", "stuck.taro"])
        self.assertNotIn("cycle", result.stderr)
        self.assertEqual(result.returncode, 0)

    def test_cancelled_reload_keeps_the_module(self):
        self.write("module.taro", '{:value "original"}\n')
        self.write("next.taro", """(local t (require :@lune/task))
(local me (coroutine.running))
(t.defer (fn [] (t.cancel me)))
(coroutine.yield)
""")
        entries = ["(local module (require :./module))", '(fs.writeFile "module.taro" (fs.readFile "next.taro"))',
                   ",reload ./module", "(print (. (require :./module) :value) module.value)"]
        result = self.taro("repl", input="\n".join(entries) + "\n")
        self.assertIn("module.taro: cancelled before it loaded", result.stderr)
        self.assertNotIn("reloaded", result.stdout)
        self.assertIn("original original", result.stdout)

    def test_cancelled_load_of_a_test_file_is_an_error(self):
        self.write("a_test.taro", """(import-macros :@taro/test)
(local t (require :@lune/task))
(local me (coroutine.running))
(t.delay 0.05 (fn [] (t.cancel me)))
(t.wait 1)
(deftest never (assert-eq 1 2))
""")
        self.write("b_test.taro", "(import-macros :@taro/test)\n(deftest passes (assert-eq 1 1))\n")
        result = self.taro("test")
        self.assertIn("ERROR a_test.taro\n  cancelled before it loaded\n", result.stdout)
        self.assertIn("1 test, 1 passed, 0 failed, 1 file did not load", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_auto_has_globals_of_its_own(self):
        self.write("auto.taro", """(macro seed [] (tset _G :raw-print print) `nil)
(seed)
(fn f [n: number] -> number
  (when (. _G :raw-print) ((. _G :raw-print) "printed from auto"))
  n)
{: f}
""")
        result = self.taro("test", "--auto", "auto.taro")
        self.assertNotIn("printed from auto", result.stdout)
        self.assertEqual(result.returncode, 0)

    def test_thread_that_a_timer_reaches_through_the_globals_is_resumed(self):
        program = """(local t (require :@lune/task))
(tset _G :waiter (coroutine.running))
(t.delay 0.4 (fn [] (coroutine.resume (. _G :waiter) "woke")))
(print (coroutine.yield))
"""
        for mode, result in self.modes(program):
            with self.subTest(mode=mode):
                self.assertEqual(result.stdout.splitlines(), ["woke"])
                self.assertEqual(result.returncode, 0)

    def test_a_cancelled_wait_does_not_keep_the_program_running(self):
        # Lune 0.10.4 never ends where such a wait is collected, so the watcher must not collect after a cancel.
        # The raw yield is resumed after the watcher would have collected, and before the cancelled time is up.
        self.write("main.taro", """(local task (require :@lune/task))
(local worker (task.spawn (fn [] (task.wait 5) nil)))
(task.wait 0.1)
(task.cancel worker)
(local here (coroutine.running))
(task.spawn (fn [] (for [i 1 20] (task.wait 0.05)) (task.spawn here) nil))
(coroutine.yield)
(print :done)
""")
        result = subprocess.run(["lune", "run", str(CLI), "main.taro"], cwd=self.directory, capture_output=True, text=True, timeout=30)
        self.assertEqual((result.stdout, result.stderr, result.returncode), ("done\n", "", 0))

    def test_program_that_cancelled_or_closed_a_waiting_thread_ends(self):
        # The thread yields before, so that the watcher has collected, and after, where a collection would
        # keep the process running for good. Each run has the time limit of self.lune.
        pause = "(t.spawn (fn [] (for [i 1 6] (t.wait 0.05)) (t.spawn here) nil))\n(coroutine.yield)\n"
        for stop in ["t.cancel", "coroutine.close"]:
            program = ("(local t (require :@lune/task))\n(local here (coroutine.running))\n" + pause
                       + "(local worker (t.spawn (fn [] (t.wait 2) nil)))\n(t.wait 0.1)\n"
                       + f"({stop} worker)\n" + pause + '(print "done")\n')
            # The second then yields with nothing to resume it, which is not reported after a cancel.
            for name, ending in [("ends", ""), ("yields for good", "(coroutine.yield)\n")]:
                for mode, result in self.modes(program + ending):
                    with self.subTest(stop=stop, program=name, mode=mode):
                        self.assertEqual((result.stdout, result.stderr, result.returncode), ("done\n", "", 0))
        self.write("closes.luau", """local task = require("@lune/task")
return function()
\tlocal worker = task.spawn(function() task.wait(2) end)
\ttask.wait(0.1)
\tcoroutine.close(worker)
end
""")
        self.write("main.taro", "(local t (require :@lune/task))\n(local close (require :./closes))\n(local here (coroutine.running))\n"
                   + "(close)\n" + pause + '(print "done")\n')
        result = self.taro("main.taro")
        self.assertEqual((result.stdout, result.stderr, result.returncode), ("done\n", "", 0))

    def test_tests_go_on_after_a_test_cancelled_a_waiting_thread(self):
        self.write("a_test.taro", """(import-macros :@taro/test)
(local t (require :@lune/task))
(deftest closes
  (local worker (t.spawn (fn [] (t.wait 2) nil)))
  (t.wait 0.1)
  (coroutine.close worker))
(deftest cancelled
  (local me (coroutine.running))
  (t.spawn (fn [] (t.wait 0.05) (t.cancel me) nil))
  (t.wait 1))
(deftest passes (assert-eq 1 1))
""")
        result = self.taro("test")
        self.assertIn("FAIL cancelled\n  cancelled before it ended\n", result.stdout)
        self.assertIn("3 tests, 2 passed, 1 failed", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_other_commands_end_at_once(self):
        self.write("a_test.taro", FOREVER + "(print \"loaded\")\n"
                   '(import-macros :@taro/test)\n(deftest passes (assert-eq 1 1))\n')
        result = self.taro("test", "a_test.taro")
        self.assertIn("1 test, 1 passed, 0 failed", result.stdout)
        self.assertEqual(result.returncode, 0)
        self.write("tasks.taro", "; tasks.taro\n" + FOREVER + '(task :go "Go" nil)\n')
        result = self.taro("tasks")
        self.assertEqual(result.stdout.split(), ["go", "Go"])
        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
