"""Checks of how the taro command runs a program and ends, and of what it writes and reports."""

from pathlib import Path
import http.server
import os
import json
import socket
import stat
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

    SOURCE = "(print 1)\n"

    def refused(self, source, out, why):
        """Each command that writes one file refuses `out`, and leaves the directory as it was."""
        before = {path.name: path.read_bytes() for path in self.directory.iterdir()}
        for command in [["build"], ["-c"]]:
            with self.subTest(command=command, out=out):
                result = self.taro(*command, source, "-o", out)
                self.assertEqual(result.returncode, 1)
                self.assertRegex(result.stderr, why)
                self.assertEqual({path.name: path.read_bytes() for path in self.directory.iterdir()}, before)

    def test_the_input_is_not_replaced(self):
        # A script needs no extension.
        self.write("script", self.SOURCE)
        spellings = ["script", "./script", str(self.directory / "script")]
        if (self.directory / "SCRIPT").exists():
            spellings.append("SCRIPT")
        try:
            os.symlink("script", self.directory / "link.luau")
            spellings.append("link.luau")
        except OSError:
            pass  # Windows allows links only to some users.
        for out in spellings:
            self.refused("script", out, "the output is the input file")
        self.write("keep.taro", self.SOURCE)
        for out in ["keep.taro", "./keep.taro", str(self.directory / "keep.taro")]:
            self.refused("keep.taro", out, "the output is the input file")

    def test_taro_source_is_not_written(self):
        self.write("keep.taro", self.SOURCE)
        self.write("other.taro", "(print 2)\n")
        for out in ["other.taro", "new.taro", "new.TARO"]:
            self.refused("keep.taro", out, "ends in .taro")

    def test_another_output_is_written(self):
        self.write("keep.taro", self.SOURCE)
        for command in [["build"], ["-c"], ["build"]]:
            self.assertEqual(self.taro(*command, "keep.taro", "-o", "keep.luau").returncode, 0)
        self.assertEqual(self.lune("keep").stdout, "1\n")

    def test_a_name_that_windows_shortens_is_refused(self):
        self.write("input.taro", self.SOURCE)
        self.write("other.taro", "(print 2)\n")
        for out in ["other.taro.", "other.TARO. ."]:
            self.refused("input.taro", out, "would be Taro source")

    def test_a_directory_builds_into_a_name_that_ends_in_taro(self):
        (self.directory / "src").mkdir()
        self.write("src/main.taro", self.SOURCE)
        for out in [".taro", "built.taro"]:
            with self.subTest(out=out):
                result = self.taro("build", "src", "-o", out)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((self.directory / out / "main.luau").is_file())

    def test_a_copy_with_other_times_is_replaced(self):
        # The same text, with times that differ by less than a millisecond.
        self.write("input.taro", self.SOURCE)
        self.write("out.luau", self.SOURCE)
        for name, nanoseconds in [("input.taro", 100_000), ("out.luau", 900_000)]:
            stamp = 1_600_000_000_000_000_000 + nanoseconds
            os.utime(self.directory / name, ns=(stamp, stamp))
        if (self.directory / "input.taro").stat().st_mtime_ns == (self.directory / "out.luau").stat().st_mtime_ns:
            self.skipTest("the file system does not keep times this precisely")
        result = self.taro("build", "input.taro", "-o", "out.luau")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual((self.directory / "out.luau").read_text(), self.SOURCE)

    def check(self, *args, input=None):
        result = self.taro("check", "--json", *args, input=input)
        return result.returncode, json.loads(result.stdout)

    def test_a_missing_path_leaves_every_given_file_unchecked(self):
        (self.directory / "src").mkdir()
        self.write("src/a.taro", "(print 1)\n")
        self.write("e.taro", "(print (+ 1 :a))\n")
        failure = "nothing.taro: no such file or directory"
        self.assertEqual(self.check("e.taro", "nothing.taro"), (1, {
            "diagnostics": [], "unchecked": ["e.taro", "nothing.taro"], "failure": failure}))
        self.assertEqual(self.check("nothing.taro", "src", "src/a.taro", "./e.taro"), (1, {
            "diagnostics": [], "unchecked": ["nothing.taro", "src/a.taro", "e.taro"], "failure": failure}))
        texts = json.dumps({"new.taro": "1\n"})
        self.assertEqual(self.check("--unsaved", "new.taro", "nothing.taro", input=texts), (1, {
            "diagnostics": [], "unchecked": ["new.taro", "nothing.taro"], "failure": failure}))
        # The text is as it was.
        result = self.taro("check", "e.taro", "nothing.taro")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", failure + "\n"))

    def test_a_path_that_cannot_be_listed_keeps_the_first_failure(self):
        self.write("file", "")
        self.assertEqual(self.check("nothing.taro", "file/below.taro"), (1, {
            "diagnostics": [], "unchecked": ["nothing.taro", "file/below.taro"],
            "failure": "nothing.taro: no such file or directory"}))

    def test_a_path_below_a_file_is_a_path_that_does_not_exist(self):
        self.write("file", "")
        self.write("e.taro", "1\n")
        failure = "file/below.taro: no such file or directory"
        self.assertEqual(self.check("e.taro", "file/below.taro"), (1, {
            "diagnostics": [], "unchecked": ["e.taro", "file/below.taro"], "failure": failure}))
        self.assertEqual(self.check("file/below.taro"), (1, {
            "diagnostics": [], "unchecked": ["file/below.taro"], "failure": failure}))
        for command in ["check", "fmt"]:
            with self.subTest(command=command):
                result = self.taro(command, "file/below.taro")
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", failure + "\n"))

    def test_other_checks_that_end_early(self):
        self.write("e.taro", "1\n")
        code, report = self.check("--unsaved", "e.taro", input="[")
        self.assertEqual((code, report["unchecked"]), (2, ["e.taro"]))
        # No file was given that could be checked.
        (self.directory / "empty").mkdir()
        self.assertEqual(self.check("empty"), (1, {
            "diagnostics": [], "unchecked": [], "failure": "empty: no .taro files to check"}))

    def link(self, make, target, link, directory=False):
        path = self.directory / link
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if directory:
                os.symlink(target, path, target_is_directory=True)
            elif make is os.link:
                os.link(self.directory / target, path)
            else:
                os.symlink(target, path)
        except OSError as problem:
            self.skipTest(f"the system refuses to make a link: {problem}")

    def put(self, name, text):
        (self.directory / name).parent.mkdir(parents=True, exist_ok=True)
        self.write(name, text)

    def bytes_of(self, *names):
        return [(self.directory / name).read_bytes() for name in names]

    def test_build_replaces_a_link_in_the_output(self):
        for number, (label, make, named) in enumerate([("to the input", os.symlink, "a"), ("to another input", os.symlink, "b"),
                                                        ("hard", os.link, "a"), ("to nothing yet", os.symlink, "new")]):
            with self.subTest(label):
                source, out = f"source{number}", f"dist{number}"
                self.put(f"{source}/a.taro", "(print 5)\n")
                self.put(f"{source}/b.taro", "(print 6)\n")
                before = self.bytes_of(f"{source}/a.taro", f"{source}/b.taro")
                target = f"{source}/{named}.taro"
                self.link(make, target if make is os.link else f"../{target}", f"{out}/a.luau")
                for _ in range(2):
                    self.assertEqual(self.taro("build", source, "-o", out).returncode, 0)
                self.assertEqual(self.bytes_of(f"{source}/a.taro", f"{source}/b.taro"), before)
                self.assertFalse((self.directory / source / "new.taro").exists())
                self.assertFalse((self.directory / out / "a.luau").is_symlink())
                self.assertEqual(self.lune(f"{out}/a").stdout, "5\n")

    def test_build_of_one_file_and_print_replace_a_link(self):
        self.put("a.taro", "(print 5)\n")
        self.put("b.taro", "(print 6)\n")
        before = self.bytes_of("a.taro", "b.taro")
        for out, args in [("built.luau", ["build", "a.taro", "-o", "built.luau"]), ("printed.luau", ["-c", "a.taro", "-o", "printed.luau"])]:
            with self.subTest(out):
                self.link(os.symlink, "b.taro", out)
                self.assertEqual(self.taro(*args).returncode, 0)
                self.assertEqual(self.bytes_of("a.taro", "b.taro"), before)
                self.assertFalse((self.directory / out).is_symlink())
                self.assertEqual(self.lune(out.removesuffix(".luau")).stdout, "5\n")

    def test_build_refuses_a_linked_directory_of_the_source(self):
        mark = "-- Written by taro build. It is replaced or removed on the next build.\n"
        cases = [
            # The files of the source directory that the output links to.
            ("where its own copy would go", "sub", {"main.taro": "(print 5)\n", "helper.luau": "return 1\n"}),
            ("another directory", "other", {"main.luau": "return 2\n"}),
            ("a hidden one", ".private", {"main.luau": "return 2\n"}),
            ("with a file to remove", "sub", {".luaurc": mark + '{"aliases": {}}\n', "main.taro": "(print 5)\n"}),
        ]
        for number, (label, linked, files) in enumerate(cases):
            with self.subTest(label):
                source, out = f"source{number}", f"dist{number}"
                self.put(f"{source}/sub/main.taro", "(print 5)\n")
                names = [f"{source}/{linked}/{name}" for name in files]
                for name, text in zip(names, files.values()):
                    self.put(name, text)
                before = self.bytes_of(*names)
                listed = sorted(os.listdir(self.directory / source / linked))
                self.link(os.symlink, f"../{source}/{linked}", f"{out}/sub", directory=True)
                result = self.taro("build", source, "-o", out)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"{out}/sub: this directory of the output is {source}/{linked} of the source", result.stderr)
                self.assertEqual(self.bytes_of(*names), before)
                self.assertEqual(sorted(os.listdir(self.directory / source / linked)), listed)
                self.assertEqual(os.listdir(self.directory / out), ["sub"])

    def test_build_takes_an_output_with_directories_of_its_own(self):
        self.put("sub/main.taro", "(print 5)\n")
        # Inside the source, however its path is spelled, and a link that leads to no source.
        for out in ["dist", "dist", str(self.directory / "dist")]:
            self.assertEqual(self.taro("build", ".", "-o", out).returncode, 0)
        self.put("src/sub/main.taro", "(print 5)\n")
        (self.directory / "elsewhere").mkdir()
        self.link(os.symlink, "../elsewhere", "out/sub", directory=True)
        self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
        self.assertEqual(self.lune("out/sub/main").stdout, "5\n")

    def test_build_into_the_input_keeps_its_luau_files(self):
        self.put("shared.luau", "return 1\n")
        self.put("src/main.taro", "(print (require :./helper))\n")
        self.put("src/helper.luau", "return 1\n")
        self.assertEqual(self.taro("build", "src", "-o", "src").returncode, 0)
        self.assertEqual(self.bytes_of("src/helper.luau"), [b"return 1\n"])
        self.assertEqual(self.lune("src/main").stdout, "1\n")
        # A source that is a link stays one.
        (self.directory / "src/main.luau").unlink()
        self.link(os.symlink, "../shared.luau", "src/linked.luau")
        self.assertEqual(self.taro("build", "src", "-o", "src").returncode, 0)
        self.assertTrue((self.directory / "src/linked.luau").is_symlink())

    def test_build_and_print_write_to_a_device_and_a_pipe(self):
        if os.name != "nt" and os.geteuid() == 0:
            self.skipTest("root could replace a device")
        self.write("a.taro", "(print 5)\n")
        commands = [["-c", "a.taro", "-o"], ["build", "a.taro", "-o"]]
        for command in commands:
            for out in [os.devnull] + ([] if os.name == "nt" else ["/dev/stdout"]):
                with self.subTest(command=command[0], out=out):
                    result = self.taro(*command, out)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertNotIn("panic", result.stderr)
                    if out == "/dev/stdout":
                        self.assertIn("return print(5)", result.stdout)
        if os.name == "nt":
            return
        # A directory build cannot go there, and says so without more.
        self.put("src/main.taro", "(print 5)\n")
        self.assertNotIn("panic", self.taro("build", "src", "-o", os.devnull).stderr)
        # Standard output that goes to a file is a link to one, and stays.
        with (self.directory / "out.txt").open("wb") as out:
            subprocess.run(["lune", "run", str(CLI), "-c", "a.taro", "-o", "/dev/stdout"], cwd=self.directory, stdout=out, timeout=120, check=True)
        self.assertIn(b"return print(5)", (self.directory / "out.txt").read_bytes())
        for number, command in enumerate(commands):
            for linked in [False, True]:
                with self.subTest(command=command[0], linked=linked):
                    pipe = self.directory / f"pipe{number}{linked}"
                    os.mkfifo(pipe)
                    out = pipe
                    if linked:
                        out = self.directory / f"link{number}"
                        os.symlink(pipe, out)
                    read = []
                    reader = threading.Thread(target=lambda: read.append(pipe.read_bytes()), daemon=True)
                    reader.start()
                    result = self.taro(*command, str(out))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertNotIn("panic", result.stderr)
                    reader.join(30)
                    self.assertIn(b"return print(5)", read[0])
                    self.assertTrue(stat.S_ISFIFO(os.stat(out).st_mode))
                    self.assertEqual(out.is_symlink(), linked)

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


if __name__ == "__main__":
    unittest.main()
