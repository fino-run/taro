// Runs `taro check --json` on the text of open files, and finds the ranges of what it reports.
// Kept apart from the VS Code API so it can be tested with plain Node.
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { formFrom, readForms } = require("./forms");
const { endProcesses, ownGroup, split, startError } = require("./run");

/**
 * @typedef {{file?: string, line?: number, column?: number, severity: "error" | "warning",
 *   kind: string, message: string}} Problem Lines and columns start at 1, and columns count bytes.
 * @typedef {{diagnostics: Problem[], unchecked: string[], failure?: string}} Result
 */

/** One run of the checker on `files`, the text of each file by its path relative to `cwd`. */
class Check {
  /**
   * @param {string[]} command The executable and any arguments before `check`, such as ["taro"].
   * @param {{[path: string]: string}} files
   * @param {{cwd?: string, timeout?: number}} [options]
   */
  constructor(command, files, options = {}) {
    /** @type {Promise<Result>} Rejects if there is no result, as after `stop`. */
    this.result = new Promise((resolve, reject) => {
      const [executable, args] = split(command);
      // `check` works in a directory under this one, which is left behind if the check is stopped.
      this.directory = fs.mkdtempSync(path.join(os.tmpdir(), "taro-"));
      const names = Object.keys(files).map((name) => (name.startsWith("-") ? `./${name}` : name));
      this.child = spawn(executable, [...args, "check", "--json", "--unsaved", ...names], {
        cwd: options.cwd,
        env: { ...process.env, TMPDIR: this.directory, TEMP: this.directory, TMP: this.directory },
        windowsHide: true,
        ...ownGroup,
      });
      const seconds = (options.timeout ?? 60000) / 1000;
      // A macro can run without end.
      const timer = setTimeout(() => this.stop(`the check did not end in ${seconds} seconds`), seconds * 1000);
      const stdout = [];
      const stderr = [];
      this.child.stdout.on("data", (chunk) => stdout.push(chunk));
      this.child.stderr.on("data", (chunk) => stderr.push(chunk));
      const end = (settle) => {
        clearTimeout(timer);
        this.ended = true;
        this.clean();
        settle();
      };
      this.child.on("error", (error) => end(() => reject(startError(executable, error))));
      this.child.on("close", (code, signal) => end(() => {
        if (this.stopped) {
          reject(new Error(this.stopped));
          return;
        }
        try {
          resolve(JSON.parse(Buffer.concat(stdout).toString("utf8")));
        } catch {
          const message = Buffer.concat(stderr).toString("utf8").trim();
          reject(new Error(message.startsWith("Usage:")
            ? "this Taro cannot check for an editor, which needs one later than 0.3.0"
            : message || `${executable} exited with ${signal ?? `code ${code}`}`));
        }
      }));
      this.child.stdin.on("error", () => {}); // reported through close or error
      this.child.stdin.end(JSON.stringify(files), "utf8");
    });
  }

  clean() {
    try {
      fs.rmSync(this.directory, { recursive: true, force: true });
    } catch {
      // A program in it has not ended yet.
    }
  }

  /** Ends the check, whose result then rejects with `reason`. */
  stop(reason = "the check was stopped") {
    if (this.ended || this.stopped || this.child?.pid === undefined) {
      return;
    }
    this.stopped = reason;
    endProcesses(this.child);
    this.clean();
  }
}

/**
 * Finds the range of a problem in `text`, for one line: the form that starts at its place, or else
 * the word there. Lines and characters start at 0, and characters are UTF-16, as in VS Code.
 * @param {string} text
 * @returns {(problem: Problem) => {line: number, start: number, end: number}}
 */
function rangeFinder(text) {
  const lines = text.split(/\r\n|\r|\n/);
  const starts = [0];
  for (const { 0: ending, index } of text.matchAll(/\r\n|\r|\n/g)) {
    starts.push(index + ending.length);
  }
  let forms;
  return ({ line: row = 1, column = 1 }) => {
    const line = Math.min(row, lines.length) - 1;
    const content = lines[line];
    const start = Buffer.from(content, "utf8").subarray(0, column - 1).toString("utf8").length;
    forms ??= readForms(text);
    const form = formFrom(forms, starts[line] + start);
    const word = content.slice(start).match(/^([^\s()[\]{}"'`;,]+|\S|)/)[0];
    const end = form ? form.end - starts[line] : start + word.length;
    return { line, start, end: Math.min(end, content.length) };
  };
}

module.exports = { Check, rangeFinder };
