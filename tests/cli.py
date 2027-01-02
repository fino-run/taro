"""Checks of how the taro command runs a program and ends."""

from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parent.parent
CLI = str(ROOT / "cli.luau")

# Prints "end of file", then what two pending threads print. A form that ends a program can follow.
PENDING = """(local t (require :@lune/task))
(t.delay 0.2 (fn [] (print "later")))
(t.spawn (fn [] (t.wait 0.05) (print "spawned, woke")))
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

    def modes(self, program):
        """Runs a program in each way that taro runs one."""
        yield "file", self.taro(self.write("main.taro", program))
        yield "-e", self.taro("-e", program)
        yield "standard input", self.taro("-", input=program)
        self.write("tasks.taro", f'; tasks.taro\n(task :go "Go"\n{program}\nnil)\n')
        yield "task", self.taro("task", "--quiet", "go")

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
(t.delay 0.2 (fn [] (print "from the file")))
(task :first "First" (t.delay 0.1 (fn [] (print "from first"))))
(task :second {:depends [:first]} "Second" (print "second"))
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
        self.write("server.taro", """(local t (require :@lune/task))
(net.serve (assert (tonumber ...))
  (fn [request]
    (when (= request.path "/stop")
      (t.delay 0.2 (fn [] (process.exit 0))))
    (.. "hello " request.path)))
; Ends the server if the test cannot.
(t.delay 120 (fn [] (process.exit 2)))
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
