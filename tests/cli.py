"""Checks of how the taro command runs a program and ends."""

from pathlib import Path
import http.server
import json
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


class AutoTests(unittest.TestCase):
    setUp = CliTests.setUp
    write = CliTests.write
    lune = CliTests.lune
    taro = CliTests.taro

    def auto(self, source):
        self.write("a.taro", source)
        return self.taro("test", "--auto", "a.taro")

    def test_a_case_that_no_clause_matches_is_a_failure(self):
        self.write("other.taro", "(fn pick [x: number] -> number (case x 1 2))\n{: pick}\n")
        result = self.auto("""(type-alias Shape (| {:tag "circle" :r number} {:tag "rect" :w number}))
(local other (require :./other))
(macro one [x] `(case ,x 1 2))
(fn area [s: Shape] -> number (case s {:tag :circle : r} r))
(fn matched [s: Shape] -> number (match s {:tag :circle : r} r))
(fn caught [x: number] -> number (case-try x 1 2 (catch 3 4)))
(fn from-macro [x: number] -> number (one x))
(fn several [x: number] -> (values number string) (case x 1 (values 1 :a)))
(fn shadowed [error: string x: number] -> number (case x 1 2))
(fn calls [x: number] -> number (area {:tag :rect :w x}))
(fn elsewhere [x: number] -> number (other.pick x))
(fn in-coroutine [x: number] -> number ((coroutine.wrap (fn [] -> number (case x 1 2)))))
{: area : matched : caught : from-macro : several : shadowed : calls : elsewhere : in-coroutine}
""")
        self.assertIn('FAIL a.taro: (area {:tag "rect" :w 0})\n  a.taro:4:', result.stdout)
        self.assertIn("FAIL a.taro: (elsewhere 0)\n  other.taro:1:", result.stdout)
        self.assertEqual(result.stdout.count("no case matched"), 9, result.stdout)
        self.assertIn("9 functions, 0 passed, 9 failed, 0 skipped", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_the_same_error_from_the_function_itself_refuses_the_argument(self):
        # Some of these compile to the line that a case without a match writes.
        result = self.auto("""(macro boom [] `(error "no case matched"))
(macro built [] (list (sym :error) "no case matched"))
(fn in-if [x: number] -> number (if (> x 0) x (error "no case matched")))
(fn in-when [x: number] -> number (when (< x 0) (error "no case matched")) x)
(fn in-arm [x: number] -> number (case x 1 2 _ (if (< x 0) (error "no case matched") 3)))
(fn from-macro [x: number] -> number (when (< x 0) (boom)) x)
(fn from-built [x: number] -> number (when (< x 0) (built)) x)
(fn spread [x: number] -> number
  (when (< x 0)
    (error
      "no case matched"))
  x)
(fn threaded [x: number] -> number (when (< x 0) (-> "no case matched" error)) x)
(fn as-value [x: number] -> number (local e error) (when (< x 0) (e "no case matched")) x)
(fn with-level [x: number] -> number (when (< x 0) (error "no case matched" 2)) x)
(fn rethrown [x: number] -> number
  (local (ok _) (pcall (fn [] -> number (case x 1 2))))
  (if (or ok (> x 0)) x (error "no case matched")))
{: in-if : in-when : in-arm : from-macro : from-built : spread : threaded : as-value : with-level : rethrown}
""")
        self.assertIn("10 functions, 10 passed, 0 failed, 0 skipped", result.stdout)
        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
