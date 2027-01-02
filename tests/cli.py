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

    def files(self, files):
        for name, source in files.items():
            path = self.directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source.encode())

    def fails(self, args, *lines, input=None):
        """Runs taro, and expects these lines on standard error and a failure."""
        result = self.taro(*args, input=input)
        self.assertEqual((result.returncode, result.stderr.splitlines()), (1, list(lines)))

    def output(self):
        out = self.directory / "out"
        return {path.relative_to(out).as_posix(): path.read_bytes() for path in sorted(out.rglob("*")) if path.is_file()}

    MISSING = ("(local a (require :./gone))\n"
               "(print a (require\n"
               '         "@taro/nope") (require :@lune/nope))\n'
               "(local b (require :@nowhere/x))\n"
               "(if b (print (require :@lib/gone) (require :lib/x)))\n")
    REPORTED = [
        "src/main.taro:1:19: cannot find module ./gone",
        "src/main.taro:3:10: cannot find module @taro/nope",
        "src/main.taro:3:33: cannot find module @lune/nope",
        "src/main.taro:4:19: cannot find module @nowhere/x",
        "src/main.taro:5:23: cannot find module @lib/gone",
        "src/main.taro:5:44: cannot find module lib/x",
    ]

    def test_build_refuses_missing_modules(self):
        self.files({".luaurc": '{"aliases": {"lib": "./lib"}}', "lib/there.taro": "1\n", "src/main.taro": "(print 1)\n"})
        self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
        before = self.output()
        self.files({"src/main.taro": self.MISSING, "src/new.taro": "2\n"})
        self.fails(["build", "src", "-o", "out"], *self.REPORTED)
        self.assertEqual(self.output(), before)
        self.fails(["build", "src", "-o", "fresh"], *self.REPORTED)
        self.assertFalse((self.directory / "fresh").exists())

    def test_build_of_one_file_refuses_missing_modules(self):
        self.files({".luaurc": '{"aliases": {"lib": "./lib"}}', "src/main.taro": self.MISSING})
        self.fails(["build", "src/main.taro", "-o", "out.luau"], *self.REPORTED)
        self.assertFalse((self.directory / "out.luau").exists())

    def test_build_refuses_a_path_that_leaves_the_directory(self):
        self.files({
            "shared/x.taro": "1\n",
            "src/main.taro": "(print (require :../shared/x))\n",
            # Out and back in: the output has another name.
            "src/back.taro": "(print (require :../src/other))\n",
            "src/other.taro": "1\n",
            "src/.hidden/h.taro": "1\n",
            "src/sub/a.taro": "(print (require :./.b) (require :../other))\n",
            "src/sub/.b.taro": "1\n",
            "src/hid.taro": "(print (require :./.hidden/h))\n",
        })
        self.fails(["build", "src", "-o", "out"],
                   "src/back.taro:1:17: the path ../src/other leaves src",
                   "src/hid.taro:1:17: ./.hidden/h is not among the files that build compiles",
                   "src/main.taro:1:17: the path ../shared/x leaves src",
                   "src/sub/a.taro:1:17: ./.b is not among the files that build compiles")
        self.assertFalse((self.directory / "out").exists())

    def test_build_of_an_init_module_at_the_top(self):
        self.files({"shared.taro": "1\n", "src/init.taro": "(print (require :./shared))\n"})
        self.fails(["build", "src", "-o", "out"], "src/init.taro:1:17: the path ./shared leaves src")
        # Its siblings are beside its directory, and @self/ is in it.
        self.files({"src/init.taro": "(print (require :./src/a) (require :@self/b))\n",
                    "src/a.taro": "1\n", "src/b.taro": "2\n",
                    "src/sub/init.taro": "(require :./a)\n"})
        self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
        self.assertEqual(self.lune("out/init").stdout, "1 2\n")

    def test_build_keeps_optional_requires(self):
        # Behind pcall, and from Luau code, a module may be missing.
        self.files({
            "src/main.taro": "(local name :./gone)\n(local (ok) (pcall require :./gone))\n(print ok (require :./old))\n"
                             "(if ok (print (require name)))\n",
            "src/old.luau": 'local ok = false\nif ok then require("./gone") require("@taro/nope") end\nreturn ok\n',
        })
        self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
        self.assertEqual(self.lune("out/main").stdout, "false false\n")

    def test_check_names_missing_modules(self):
        self.files({".luaurc": '{"aliases": {"lib": "./lib"}}', "lib/there.taro": "1\n", "src/main.taro": self.MISSING})
        self.fails(["check", "src"], *self.REPORTED)
        result = self.taro("check", "--json", "src")
        found = json.loads(result.stdout)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(found["unchecked"], [])
        self.assertEqual([f'{d["file"]}:{d["line"]}:{d["column"]}: {d["message"]}' for d in found["diagnostics"]],
                         self.REPORTED)
        self.assertEqual({(d["kind"], d["severity"]) for d in found["diagnostics"]}, {("CompileError", "error")})

    def test_check_keeps_other_diagnostics(self):
        self.files({
            "src/main.taro": '(local a (require :./gone))\n(local n: number "one")\n'
                             "(local name :./x)\n(print a n (require name) (require :./other))\n",
            "src/other.taro": "(require :./gone)\n",
        })
        self.fails(["check", "src/main.taro"],
                   "src/main.taro:1:19: cannot find module ./gone",
                   "src/other.taro:1:10: cannot find module ./gone",
                   # A name that is not written out is left to luau-analyze.
                   "src/main.taro:4:12: TypeError: Unknown require: unsupported path",
                   "src/main.taro:2:18: TypeError: Expected this to be 'number', but got 'string'")

    def test_check_names_a_module_that_a_macro_requires(self):
        self.files({"main.taro": "(macro m [] `(require :./gone))\n(print (m))\n"})
        self.fails(["check", "main.taro"], "main.taro:2:8: cannot find module ./gone")

    def test_a_require_that_the_program_binds_is_not_an_import(self):
        programs = {
            "local": "(local require (fn [p: string] p))\n(print (require :./gone))\n",
            "parameter": "(fn f [require: (-> [string] string)] (require :./gone))\n(print (f (fn [p: string] p)))\n",
            "function": "(fn require [p: string] -> string p)\n(print (require :./gone))\n",
            "table pattern": "(local {: require} {:require (fn [p: string] p)})\n(print (require :./gone))\n",
            "one of several": "(fn two [] (values (fn [p: string] p) 1))\n(local (require _) (two))\n(print (require :./gone))\n",
            "case": "(fn the [] -> (-> [string] string) (fn [p] p))\n(print (case (the) require (require :./gone)))\n",
        }
        for name, program in programs.items():
            with self.subTest(name):
                self.files({"src/main.taro": program})
                self.assertEqual(self.taro("check", "src").stderr, "")
                self.assertEqual(self.taro("build", "src", "-o", "out").stderr, "compiled 1 .taro file to out\n")
                self.assertEqual(self.lune("out/main").stdout, "./gone\n")
                self.assertEqual(self.taro("build", "src/main.taro", "-o", "one.luau").returncode, 0)

    def test_a_require_after_a_local_is_still_an_import(self):
        # The Luau has the call on the line after a local, which reads as one of its names.
        programs = {
            "do": ("(print (do (require :./gone) 42))\n", "1:21"),
            "if": ("(print (if (< 0 1) (do (require :./gone) 1) 2))\n", "1:33"),
            "beside pcall": ("(local (ok _) (pcall require :./maybe))\n(print ok (require :./gone))\n", "2:20"),
        }
        for name, (program, place) in programs.items():
            with self.subTest(name):
                self.files({"src/main.taro": program})
                line = f"src/main.taro:{place}: cannot find module ./gone"
                self.fails(["build", "src", "-o", "out"], line)
                self.fails(["check", "src"], line)
                self.fails(["build", "src/main.taro", "-o", "one.luau"], line)

    def test_a_require_with_backslashes_names_the_same_module(self):
        self.files({
            ".luaurc": '{"aliases":{"lib":"./src/lib"}}\n',
            "src/lib/paths.taro": "42\n",
            "src/main.taro": r"""(print (require ".\\lib\\paths"))
""",
            "src/init.taro": r"""(print (require ".\\src\\lib\\paths") (require "@self\\lib\\paths"))
""",
        })
        self.assertEqual(self.taro("src/main.taro").stdout, "42\n")
        self.assertEqual(self.taro("check", "src").stderr, "")
        self.assertEqual(self.taro("build", "src", "-o", "out").stderr, "compiled 3 .taro files to out\n")
        self.assertEqual(self.lune("out/main").stdout, "42\n")
        self.write_and_run("use.luau", 'require("./out")\n', "42 42\n")
        self.assertEqual(self.taro("build", "src/main.taro", "-o", "src/one.luau").returncode, 0)

    def write_and_run(self, name, source, printed):
        self.files({name: source})
        self.assertEqual(self.lune(name).stdout, printed)

    def test_build_of_one_file_takes_each_file_that_lune_loads_beside_the_output(self):
        # A .taro file of the same name, which Lune does not load, is beside each.
        for number, name in enumerate(["dep.luau", "dep.lua", "dep/init.luau", "dep/init.lua"]):
            with self.subTest(name):
                out = f"dist{number}"
                self.files({"src/main.taro": "(print (require :./dep))\n", f"{out}/dep.taro": "1\n",
                            f"{out}/{name}": "return 42\n"})
                self.assertEqual(self.taro("build", "src/main.taro", "-o", f"{out}/main.luau").returncode, 0)
                self.assertEqual(self.lune(f"{out}/main").stdout, "42\n")

    def test_build_of_one_file_takes_no_taro_file_beside_the_output(self):
        self.files({"src/main.taro": "(print (require :./dep))\n", "dist/dep.taro": "42\n"})
        self.fails(["build", "src/main.taro", "-o", "dist/main.luau"], "src/main.taro:1:17: cannot find module ./dep")

    def test_a_name_with_an_escape_is_read(self):
        self.files({"src/main.taro": '(print (require "./miss\\"ing"))\n'})
        line = 'src/main.taro:1:17: cannot find module ./miss"ing'
        self.fails(["build", "src", "-o", "out"], line)
        self.fails(["check", "src"], line)

    def test_build_of_one_file_takes_a_module_beside_the_output(self):
        self.files({"src/main.taro": "(print (require :./dep))\n", "dist/dep.luau": "return 42\n"})
        self.assertEqual(self.taro("build", "src/main.taro", "-o", "dist/main.luau").returncode, 0)
        self.assertEqual(self.lune("dist/main").stdout, "42\n")
        self.fails(["build", "src/main.taro", "-o", "other/main.luau"], "src/main.taro:1:17: cannot find module ./dep")

    def test_build_takes_another_case_where_the_file_system_does(self):
        self.files({"src/Foo.taro": "1\n", "src/main.taro": "(print (require :./foo))\n"})
        if (self.directory / "src/foo.taro").exists():
            self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
            self.assertEqual(self.lune("out/main").stdout, "1\n")
        else:
            self.fails(["build", "src", "-o", "out"], "src/main.taro:1:17: cannot find module ./foo")

    def test_each_require_has_its_own_position(self):
        self.files({"main.taro": "(macro m [] `(require :./x))\n(print (m))\n(print (require :./x))\n"})
        lines = ["main.taro:2:8: cannot find module ./x", "main.taro:3:17: cannot find module ./x"]
        self.fails(["build", "main.taro", "-o", "main.luau"], *lines)
        self.fails(["check", "main.taro"], *lines)

    def test_check_keeps_a_report_about_a_require_around_a_missing_one(self):
        self.files({"main.taro": "(print (require (require :./gone)))\n"})
        self.fails(["check", "main.taro"],
                   "main.taro:1:26: cannot find module ./gone",
                   "main.taro:1:8: TypeError: Unknown require: unsupported path")

    def test_a_field_named_require_is_not_a_binding(self):
        self.files({"src/main.taro": "(fn _f [cfg: {:label string :require string}] cfg)\n(require :./gone)\n"})
        line = "src/main.taro:2:10: cannot find module ./gone"
        self.fails(["build", "src", "-o", "out"], line)
        self.fails(["check", "src"], line)

    def test_a_bound_require_of_an_alias_is_not_an_import(self):
        self.files({
            ".luaurc": '{"aliases": {"lib": "./vendor"}}',
            "vendor/there.taro": '"there"\n',
            "src/main.taro": '(local require (fn [p: string] p))\n(print (require "@lib/miss\\"ing"))\n',
        })
        self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
        self.assertEqual(self.lune("out/main").stdout, '@lib/miss"ing\n')
        self.assertEqual(self.taro("build", "src/main.taro", "-o", "one.luau").returncode, 0)
        # An import beside a binding of require is still copied.
        self.files({"src/main.taro": "(fn f [require: number] require)\n(print (require :@lib/there) (f 1))\n"})
        self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
        self.assertEqual(self.lune("out/main").stdout, "there 1\n")

    def ignores_case(self):
        self.files({"probe": ""})
        return (self.directory / "PROBE").exists()

    def test_build_keeps_files_that_differ_in_case_apart(self):
        if self.ignores_case():
            self.skipTest("the file system ignores case")
        self.files({"src/out/dep.taro": "1\n", "src/OUT/dep.taro": "2\n", "src/main.taro": "(print (require :./out/dep))\n"})
        self.fails(["build", "src", "-o", "src/out"], "src/main.taro:1:17: ./out/dep is not among the files that build compiles")

    def test_an_init_module_at_the_top_reaches_a_file_by_another_case(self):
        self.files({"src/Foo.taro": "42\n", "src/init.taro": "(print (require :./src/foo))\n"})
        if self.ignores_case():
            self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
            self.assertEqual(self.lune("out/init").stdout, "42\n")
        else:
            self.fails(["build", "src", "-o", "out"], "src/init.taro:1:17: cannot find module ./src/foo")

    def test_build_takes_a_name_in_another_unicode_form(self):
        # E and a combining accent in the file's name, one character in the require.
        self.files({"src/E\u0301tat.taro": "42\n"})
        if not (self.directory / "src" / "\u00c9tat.taro").exists():
            self.skipTest("the file system keeps the two forms apart")
        self.files({"src/main.taro": '(print (require "./\u00c9tat"))\n',
                    "src/init.taro": '(print (require "./src/\u00c9tat"))\n'})
        self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
        for name in ["main", "init"]:
            self.assertEqual(self.lune("out/" + name).stdout, "42\n")

    def test_build_keeps_the_require_of_a_file_that_it_leaves_out(self):
        # The init module reaches a hidden file of the source directory from beside it.
        self.files({"src/.hidden/dep.luau": "return 42\n",
                    "src/init.luau": 'print(require("./src/.hidden/dep"))\nreturn nil\n'})
        self.assertEqual(self.taro("build", "src", "-o", "out").returncode, 0)
        built = (self.directory / "out" / "init.luau").read_text()
        self.assertIn('require("./src/.hidden/dep")', built)
        self.files({"use.luau": 'require("./out")\n'})
        self.assertEqual(self.lune("use").stdout, "42\n")

    def test_build_of_a_file_takes_an_alias_of_the_output(self):
        self.files({"src/main.taro": "(print (require :@settings))\n",
                    "dist/.luaurc": '{"aliases":{"settings":"./config"}}\n',
                    "dist/config.luau": "return 42\n"})
        self.assertEqual(self.taro("build", "src/main.taro", "-o", "dist/main.luau").returncode, 0)
        self.assertEqual(self.lune("dist/main").stdout, "42\n")

    def test_check_finds_unsaved_modules(self):
        self.files({"main.taro": "(print (require :./new))\n"})
        result = self.taro("check", "--unsaved", "main.taro", input=json.dumps({"new.taro": "1\n"}))
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.fails(["check", "--unsaved", "main.taro"], "main.taro:1:17: cannot find module ./other",
                   input=json.dumps({"main.taro": "(print (require :./other))\n"}))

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

    def timed_out_mcp_call(self, late):
        """Runs a program whose MCP call times out and that then collects, against a server that holds the
        answer until the program has finished, and then sends `late`, or, for a stream, sends events until
        the program has ended. Gives what the program wrote before and after that, what it wrote to
        standard error, and its exit code."""
        release = threading.Event()
        called = threading.Event()
        self.addCleanup(release.set)

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(handler, *args):
                pass

            def answer(handler, status, body):
                handler.send_response(status)
                handler.send_header("Content-Type", "application/json")
                handler.send_header("Content-Length", str(len(body)))
                handler.end_headers()
                handler.wfile.write(body)

            def do_POST(handler):
                message = json.loads(handler.rfile.read(int(handler.headers["content-length"])))
                if "id" not in message:
                    return handler.answer(202, b"")
                reply = {"jsonrpc": "2.0", "id": message["id"]}
                if message["method"] == "server/discover":
                    return handler.answer(404, b"{}")
                if message["method"] == "initialize":
                    reply["result"] = {"protocolVersion": message["params"]["protocolVersion"], "capabilities": {},
                                       "serverInfo": {"name": "slow", "version": "1"}}
                    return handler.answer(200, json.dumps(reply).encode())
                called.set()
                if late == "a stream":
                    handler.close_connection = True
                    handler.send_response(200)
                    handler.send_header("Content-Type", "text/event-stream")
                    handler.send_header("Transfer-Encoding", "chunked")
                    handler.end_headers()
                    ends = time.monotonic() + 60
                    try:
                        while not release.is_set() and time.monotonic() < ends:
                            handler.wfile.write(b"3\r\n:\n\n\r\n")
                            handler.wfile.flush()
                            release.wait(0.05)
                    except OSError:
                        pass
                    return
                release.wait(60)
                handler.close_connection = True
                try:
                    if late == "an answer":
                        handler.answer(200, json.dumps({**reply, "result": {"content": []}}).encode())
                    elif late == "an error status":
                        handler.answer(500, b"it broke")
                    elif late == "garbage":
                        handler.wfile.write(b"not HTTP\r\n\r\n")
                except OSError:
                    pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.write("main.taro", f"""(local mcp (require :@taro/mcp))
(local url "http://127.0.0.1:{server.server_port}/mcp")
(print (pcall mcp.with-client {{: url :timeout 1}} (fn [client] (client.call-tool :slow))))
(for [i 1 400000] (local _ {{}}))
(print :done)
""")
        process = subprocess.Popen(["lune", "run", str(CLI), "main.taro"], cwd=self.directory, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        # Ends a program that stays, so that the test fails and does not hang.
        watchdog = threading.Timer(30, process.kill)
        watchdog.start()
        self.addCleanup(watchdog.cancel)
        before = [process.stdout.readline(), process.stdout.readline()]
        if late == "a stream":
            process.wait()
        release.set()
        after, errors = process.communicate()
        self.assertTrue(called.is_set(), "the timeout was not of the tool call")
        return "".join(before), after, errors, process.returncode

    def test_program_ends_when_the_server_answers_after_the_timeout(self):
        before, after, errors, code = self.timed_out_mcp_call("an answer")
        self.assertIn("did not answer in 1 seconds\ndone\n", before)
        self.assertEqual((after, errors, code), ("", "", 0))

    def test_error_after_the_timeout_is_not_reported(self):
        for late in ["an error status", "garbage", "a broken connection"]:
            with self.subTest(late):
                before, after, errors, code = self.timed_out_mcp_call(late)
                self.assertIn("did not answer in 1 seconds\ndone\n", before)
                self.assertEqual((after, errors, code), ("", "", 0))

    def test_program_ends_while_a_late_event_stream_goes_on(self):
        before, after, errors, code = self.timed_out_mcp_call("a stream")
        self.assertIn("did not answer in 1 seconds\ndone\n", before)
        self.assertEqual((after, errors, code), ("", "", 0))

    def test_answer_in_several_pieces_is_complete(self):
        text = "".join(f"line {number} " for number in range(2000))

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(handler, *args):
                pass

            def pieces(handler, kind, body, chunked):
                handler.send_response(200)
                handler.send_header("Content-Type", kind)
                if chunked:
                    handler.send_header("Transfer-Encoding", "chunked")
                else:
                    handler.send_header("Content-Length", str(len(body)))
                handler.end_headers()
                for start in range(0, len(body), 1000):
                    piece = body[start:start + 1000]
                    handler.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece) if chunked else piece)
                    handler.wfile.flush()
                    time.sleep(0.005)
                if chunked:
                    handler.wfile.write(b"0\r\n\r\n")

            def do_POST(handler):
                message = json.loads(handler.rfile.read(int(handler.headers["content-length"])))
                if "id" not in message:
                    return handler.pieces("application/json", b"", False)
                if message["method"] == "server/discover":
                    handler.send_response(404)
                    handler.send_header("Content-Length", "0")
                    return handler.end_headers()
                if message["method"] == "initialize":
                    result = {"protocolVersion": message["params"]["protocolVersion"], "capabilities": {},
                              "serverInfo": {"name": "pieces", "version": "1"}}
                else:
                    result = {"content": [{"type": "text", "text": text}]}
                body = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}).encode()
                way = message.get("params", {}).get("name")
                if way == "events":
                    return handler.pieces("text/event-stream", b": ping\n\n" * 300 + b"data: " + body + b"\n\n", True)
                handler.pieces("application/json", body, way == "chunks")

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.write("main.taro", f"""(local mcp (require :@taro/mcp))
(mcp.with-client {{:url "http://127.0.0.1:{server.server_port}/mcp" :timeout 30}}
  (fn [client]
    (each [_ way (ipairs ["events" "chunks" "length"])]
      (print (. (client.call-tool way) :text)))))
""")
        result = self.taro("main.taro")
        self.assertEqual((result.stdout.split("\n"), result.stderr), ([text] * 3 + [""], ""))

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
(fn no-caller [x: number] -> number (when (< x 0) ((coroutine.wrap error) "no case matched")) x)
{: in-if : in-when : in-arm : from-macro : from-built : spread : threaded : as-value : with-level : rethrown
 : no-caller}
""")
        self.assertIn("11 functions, 11 passed, 0 failed, 0 skipped", result.stdout)
        self.assertEqual(result.returncode, 0)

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
