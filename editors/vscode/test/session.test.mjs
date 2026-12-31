// Evaluates code through the repository's own CLI, and finds forms in source.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { Session } = require("../src/session.js");
const { readForms, formAt, topLevelFormAt } = require("../src/forms.js");
const root = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const command = ["lune", "run", join(root, "cli.luau")];
const skip = spawnSync("lune", ["--version"]).error ? "lune is not installed" : false;

test("evaluates code in one session", { skip }, async () => {
  const session = new Session(command, { cwd: root });
  const replies = await Promise.all([
    session.request({ op: "eval", code: '(fn half [x] (/ x 2)) (print "é")' }),
    session.request({ op: "eval", code: "(half 5)" }),
    session.request({ op: "eval", code: '"\u2028"' }),
    session.request({ op: "eval", code: "(nope)", file: "examples/words.taro", line: 3, column: 2 }),
  ]);
  assert.deepEqual(replies, [
    { id: 1, values: [], out: "é\n" },
    { id: 2, values: ["2.5"] },
    { id: 3, values: ['"\u2028"'] },
    { id: 4, error: { message: "unknown name nope", file: "examples/words.taro", line: 3, column: 3 } },
  ]);
  session.dispose();
  await assert.rejects(session.request({ op: "eval", code: "1" }), { message: "the Taro session has ended" });
});

test("stops a program that does not end", { skip }, async () => {
  const session = new Session(command, { cwd: root });
  await session.request({ op: "describe" });
  const endless = session.request({ op: "eval", code: "(while true nil)" });
  setTimeout(() => session.dispose(), 50);
  await assert.rejects(endless, { message: "the Taro session was stopped" });
});

test("stops the program that a launcher runs", { skip: skip || process.platform === "win32" }, async () => {
  const launcher = ["sh", "-c", 'lune run "$0" "$@"; exit', join(root, "cli.luau")];
  const session = new Session(launcher, { cwd: root });
  const { values } = await session.request({ op: "eval", code: '(. (process.exec "sh" ["-c" "echo $PPID"]) :stdout)' });
  const pid = values[0].match(/\d+/)[0];
  const endless = session.request({ op: "eval", code: "(while true nil)" });
  session.dispose();
  await assert.rejects(endless);
  await new Promise((resolve) => setTimeout(resolve, 200));
  // Gone, or a zombie that its new parent has not collected.
  assert.match(spawnSync("ps", ["-o", "stat=", "-p", pid], { encoding: "utf8" }).stdout, /^(Z.*)?\s*$/);
});

test("says why a session did not start", async () => {
  await assert.rejects(new Session(["taro-command-that-does-not-exist"]).request({ op: "describe" }), {
    message: "cannot run taro-command-that-does-not-exist: set taro.command to the Taro command line",
  });
  assert.throws(() => new Session([]), /non-empty array/);
});

test("names a Taro that has no editor protocol", { skip }, async () => {
  // An older Taro prints its usage and exits.
  await assert.rejects(new Session([...command, "tasks"], { cwd: root }).request({ op: "describe" }), /^Error: Usage:/);
});

// Each `|` is a place for the cursor; `find` gives the same form for all of them.
function finds(find, marked, expected) {
  const parts = marked.split("|");
  const text = parts.join("");
  let offset = 0;
  for (const part of parts.slice(0, -1)) {
    offset += part.length;
    const form = find(text, offset);
    assert.equal(form && text.slice(form.start, form.end), expected, `${JSON.stringify(marked)} at ${offset}`);
  }
}

test("finds the form at the cursor", () => {
  finds(formAt, "(a) |(b [1 2] | c)|\n|\n; note|", "(b [1 2]  c)");
  finds(formAt, "(b |[1 2]| c)", "[1 2]");
  finds(formAt, "(b [|on|e| two])", "one");
  finds(formAt, "(b)|(c)", "(b)");
  finds(formAt, "(f |`(a ,b)| c)", "`(a ,b)");
  finds(formAt, '(f |"\\") ;("| c) ; (x)', '"\\") ;("');
  finds(formAt, "(f |map<A,B>| c)", "map<A,B>");
  finds(formAt, "|#(+ $1 1)|", "#(+ $1 1)");
  finds(formAt, "(a [b) |(c)|", "(c)");
  finds(formAt, "(a |(b)|", "(b)");
  finds(formAt, `[${"1 ".repeat(200000)}\n|(b)|`, "(b)");
  finds(formAt, "#!/usr/bin/env taro|\n; |note", undefined);
});

test("finds the top-level form at the cursor", () => {
  finds(topLevelFormAt, "(a)\n|(b |[1 |2]| c)| | ; x|\n|\n(d)", "(b [1 2] c)");
  finds(topLevelFormAt, "| (a)", undefined);
});

test("reads every example as the reader does", { skip }, () => {
  for (const name of readdirSync(join(root, "examples")).filter((name) => name.endsWith(".taro"))) {
    const text = readFileSync(join(root, "examples", name), "utf8");
    const forms = readForms(text);
    // What is left without the top-level forms is comments and space.
    let rest = "";
    let at = 0;
    for (const form of forms) {
      rest += `${text.slice(at, form.start)}\n`;
      at = form.end;
    }
    assert.match(rest + text.slice(at), /^(\s|;.*)*$/, name);
  }
});
