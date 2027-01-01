// Checks text as the extension does, through the repository's own CLI, and finds the ranges of problems.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { Check, rangeFinder } = require("../src/check.js");
const root = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const command = ["lune", "run", join(root, "cli.luau")];
const skip = spawnSync("lune", ["--version"]).error ? "lune is not installed" : false;

let cwd;
before(() => {
  cwd = mkdtempSync(join(tmpdir(), "taro-test-"));
  mkdirSync(join(cwd, "src"));
  writeFileSync(join(cwd, "src/calc.taro"), "(fn double [x: number] -> number (* x 2))\n{: double}\n");
});
after(() => rmSync(cwd, { recursive: true, force: true }));

/** What each problem of `result` in `text` covers. */
function covered(text, { diagnostics }) {
  const find = rangeFinder(text);
  return diagnostics.map((problem) => {
    const { line, start, end } = find(problem);
    return [problem.kind, line, text.split(/\r?\n/)[line].slice(start, end)];
  });
}

test("checks text that is not saved, with the modules it requires", { skip }, async () => {
  const text = '(local calc (require :./calc))\r\n(print "é😀" (calc.double "a")\r\n  (calc.double {:a 1\r\n                :b 2}))\r\n';
  const check = new Check(command, { "src/main.taro": text }, { cwd });
  const result = await check.result;
  assert.deepEqual(result.unchecked, []);
  assert.deepEqual(covered(text, result), [["TypeError", 1, '"a"'], ["TypeError", 2, "{:a 1"]]);
  assert.equal(existsSync(check.directory), false);
});

test("reads the result of a check whose macros print", { skip }, async () => {
  const files = { "src/main.taro": '(macro say [] (print "hello") 1)\n(print (say) (+ 1 :a))' };
  const result = await new Check(command, files, { cwd }).result;
  assert.deepEqual(covered(files["src/main.taro"], result), [["TypeError", 1, "1"]]);
});

test("reports what does not compile", { skip }, async () => {
  const files = { "src/main.taro": "(local calc (require :./calc))\n(print (calc.double 1))", "src/calc.taro": "(fn double [x" };
  const result = await new Check(command, files, { cwd }).result;
  assert.deepEqual(covered(files["src/calc.taro"], result), [["CompileError", 0, "["]]);
  assert.deepEqual(result.unchecked, ["src/main.taro", "src/calc.taro"]);
});

test("stops a check", { skip }, async () => {
  const files = { "src/main.taro": "(macro endless [] (while true nil))\n(endless)" };
  const check = new Check(command, files, { cwd });
  setTimeout(() => check.stop(), 300);
  await assert.rejects(check.result, { message: "the check was stopped" });
  check.stop(); // Nothing is left to stop.
  const slow = new Check(command, files, { cwd, timeout: 500 });
  await assert.rejects(slow.result, { message: "the check did not end in 0.5 seconds" });
  assert.equal(existsSync(check.directory) || existsSync(slow.directory), false);
});

test("says why a check did not run", async () => {
  await assert.rejects(new Check(["taro-command-that-does-not-exist"], { "a.taro": "" }).result, {
    message: "cannot run taro-command-that-does-not-exist: set taro.command to the Taro command line",
  });
  await assert.rejects(new Check([], { "a.taro": "" }).result, /non-empty array/);
});

test("names a Taro that is too old", { skip }, async () => {
  // An older Taro prints its usage, as for this command that does not take the options.
  await assert.rejects(new Check([...command, "tasks"], { "a.taro": "" }, { cwd }).result, /needs one later than 0\.3\.0/);
});

test("finds the range of a problem", () => {
  const range = (text, line, column) => {
    const at = rangeFinder(text)({ line, column });
    return [at.line, at.start, at.end];
  };
  // The outermost form that starts there, up to the end of its line.
  assert.deepEqual(range("(f (g 1) 2)", 1, 4), [0, 3, 8]);
  assert.deepEqual(range("(f\n  1)", 1, 1), [0, 0, 2]);
  // Inside a form, the word, or one character.
  assert.deepEqual(range("(f a.b)", 1, 6), [0, 5, 6]);
  assert.deepEqual(range("(f a", 1, 1), [0, 0, 1]);
  // Columns count bytes, and characters UTF-16.
  assert.deepEqual(range('(f "é😀" ab)', 1, 13), [0, 9, 11]);
  // A problem with no place, or one past the end.
  assert.deepEqual(range("(f a)\n", undefined, undefined), [0, 0, 5]);
  assert.deepEqual(range("(f a)", 9, 9), [0, 5, 5]);
});
