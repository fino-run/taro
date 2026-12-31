// A `taro repl --json` session: a request and a reply on each line. Kept apart from the VS Code
// API so it can be tested with plain Node. docs/reference.md describes the protocol.
const { spawn, spawnSync } = require("node:child_process");
const { split, startError } = require("./run");

const windows = process.platform === "win32";

class Session {
  /**
   * @param {string[]} command The executable and any arguments before `repl`, such as ["taro"].
   * @param {{cwd?: string}} [options]
   */
  constructor(command, options = {}) {
    const [executable, args] = split(command);
    /** @type {Map<number, {resolve: (reply: any) => void, reject: (error: Error) => void}>} */
    this.waiting = new Map();
    this.requests = 0;
    this.closed = false; // takes no more requests
    this.ended = false; // no process is left
    this.child = spawn(executable, [...args, "repl", "--json"], {
      cwd: options.cwd,
      windowsHide: true,
      detached: !windows, // in a process group, which dispose ends
    });
    const stderr = [];
    this.child.stderr.on("data", (chunk) => stderr.push(chunk));
    this.child.stdin.on("error", () => {}); // reported through close or error
    // Not node:readline, which in some versions also splits at U+2028, as JSON strings may hold.
    let partial = "";
    this.child.stdout.setEncoding("utf8").on("data", (chunk) => {
      const lines = chunk.split("\n");
      lines[0] = partial + lines[0];
      partial = lines.pop();
      lines.forEach((line) => this.receive(line));
    });
    this.child.on("error", (error) => this.end(startError(executable, error)));
    this.child.on("close", (code, signal) => {
      this.ended = true;
      const message = Buffer.concat(stderr).toString("utf8").trim();
      this.end(new Error(message || `the Taro session ended with ${signal ?? `code ${code}`}`));
    });
  }

  /**
   * Sends a request, such as { op: "eval", code: "(+ 1 2)" }.
   * @returns {Promise<any>} The reply, which holds `error` if the code failed. Rejects if the
   *   session ends first.
   */
  request(fields) {
    if (this.closed) {
      return Promise.reject(new Error("the Taro session has ended"));
    }
    this.requests += 1;
    const id = this.requests;
    return new Promise((resolve, reject) => {
      this.waiting.set(id, { resolve, reject });
      this.child.stdin.write(`${JSON.stringify({ id, ...fields })}\n`, "utf8");
    });
  }

  receive(line) {
    let reply;
    try {
      reply = JSON.parse(line);
    } catch {
      return; // not a reply
    }
    const waiting = this.waiting.get(reply?.id);
    if (waiting) {
      this.waiting.delete(reply.id);
      waiting.resolve(reply);
    }
  }

  end(error) {
    this.closed = true;
    for (const { reject } of this.waiting.values()) {
      reject(error);
    }
    this.waiting.clear();
  }

  /** Ends the session, and with it a program that does not stop. */
  dispose() {
    this.end(new Error("the Taro session was stopped"));
    const { pid } = this.child;
    if (pid === undefined || this.ended) {
      return;
    }
    // The command can be a launcher that runs Taro as a child, so end that too. This also runs
    // as VS Code closes, so it does not wait for an event.
    if (windows) {
      if (spawnSync("taskkill", ["/pid", String(pid), "/t", "/f"], { windowsHide: true }).error) {
        this.child.kill();
      }
      return;
    }
    try {
      process.kill(-pid);
    } catch {
      // It has just ended.
    }
  }
}

module.exports = { Session };
