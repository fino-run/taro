// Shows what `taro check` finds in the open Taro files, while they change: one check for the files
// of each workspace folder, with their text in the editor.
const fs = require("node:fs");
const path = require("node:path");
const vscode = require("vscode");
const { Check, rangeFinder } = require("./check");

// How long to wait for the next change.
const pause = 250;

/**
 * @param {vscode.ExtensionContext} context
 * @param {vscode.OutputChannel} output
 * @param {(document: vscode.TextDocument) => string | undefined} directoryOf Where to run `taro`.
 */
function registerDiagnostics(context, output, directoryOf) {
  /**
   * What is shown for the files of one directory, and the check that is waiting or running.
   * @typedef {{collection: vscode.DiagnosticCollection, shown: Map<string, {version?: number,
   *   items: vscode.Diagnostic[]}>, timer?: NodeJS.Timeout, check?: Check, failure?: string}} State
   * @type {Map<string, State>}
   */
  const states = new Map();

  function when(document) {
    return vscode.workspace.getConfiguration("taro", document).get("check", "onType");
  }

  function isChecked(document) {
    return document.languageId === "taro" && document.uri.scheme === "file" && when(document) !== "off";
  }

  function stop(state) {
    clearTimeout(state.timer);
    state.check?.stop();
    state.check = undefined;
  }

  function schedule(directory) {
    let state = states.get(directory);
    if (!state) {
      state = { collection: vscode.languages.createDiagnosticCollection("taro"), shown: new Map() };
      states.set(directory, state);
    }
    stop(state); // Its text is out of date.
    state.timer = setTimeout(() => run(directory, state), pause);
  }

  async function run(directory, state) {
    const documents = vscode.workspace.textDocuments.filter((document) =>
      isChecked(document) && directoryOf(document) === directory);
    if (documents.length === 0) {
      state.collection.dispose();
      states.delete(directory);
      return;
    }
    const files = Object.fromEntries(documents.map((document) =>
      [path.relative(directory, document.uri.fsPath).split(path.sep).join("/"), document.getText()]));
    const versions = new Map(documents.map((document) => [document.uri.fsPath, document.version]));
    const check = new Check(
      vscode.workspace.getConfiguration("taro", documents[0]).get("command", ["taro"]), files, { cwd: directory });
    state.check = check;
    let result;
    let failure;
    try {
      result = await check.result;
      failure = result.failure;
    } catch (error) {
      failure = error.message;
      result = { diagnostics: [], unchecked: Object.keys(files) };
    }
    if (state.check !== check) {
      return; // Another one follows.
    }
    state.check = undefined;
    show(directory, state, result, versions, files);
    if (failure && failure !== state.failure) {
      output.appendLine(failure);
      vscode.window.showWarningMessage(`Taro: ${failure.split("\n")[0]}`);
    }
    state.failure = failure;
  }

  function show(directory, state, result, versions, files) {
    const pathOf = (file) => vscode.Uri.file(path.resolve(directory, file)).fsPath;
    /** @type {Map<string, {version?: number, items: vscode.Diagnostic[]}>} */
    const shown = new Map();
    const finders = new Map();
    for (const problem of result.diagnostics) {
      // A problem without a file is about all of them.
      const file = problem.file ?? Object.keys(files)[0];
      const at = pathOf(file);
      if (!versions.has(at) && vscode.workspace.textDocuments.some((document) =>
        document.uri.fsPath === at && isChecked(document))) {
        continue; // A file of another directory, which has its own check.
      }
      if (!finders.has(at)) {
        finders.set(at, rangeFinder(files[file] ?? read(at)));
      }
      const { line, start, end } = finders.get(at)(problem);
      const item = new vscode.Diagnostic(new vscode.Range(line, start, line, end), problem.message,
        problem.severity === "error" ? vscode.DiagnosticSeverity.Error : vscode.DiagnosticSeverity.Warning);
      item.source = "taro";
      item.code = problem.kind;
      if (!shown.has(at)) {
        shown.set(at, { version: versions.get(at), items: [] });
      }
      shown.get(at).items.push(item);
    }
    // Where nothing new is known of a file's types, as when a module that it needs does not compile,
    // what was found before stays, unless the file has changed.
    for (const file of result.unchecked) {
      const at = pathOf(file);
      const before = state.shown.get(at);
      const now = shown.get(at)?.items ?? [];
      if (before?.version === versions.get(at) && now.every((item) => item.code === "CompileError")) {
        const earlier = before.items.filter((item) => item.code !== "CompileError");
        shown.set(at, { version: before.version, items: [...now, ...earlier] });
      }
    }
    for (const at of state.shown.keys()) {
      if (!shown.has(at)) {
        state.collection.delete(vscode.Uri.file(at));
      }
    }
    for (const [at, { items }] of shown) {
      state.collection.set(vscode.Uri.file(at), items);
    }
    state.shown = shown;
  }

  function read(file) {
    try {
      return fs.readFileSync(file, "utf8");
    } catch {
      return "";
    }
  }

  function changed(document) {
    const directory = isChecked(document) ? directoryOf(document) : undefined;
    if (directory !== undefined) {
      schedule(directory);
    }
  }

  function checkAll() {
    for (const directory of states.keys()) {
      schedule(directory);
    }
    vscode.workspace.textDocuments.forEach(changed);
  }

  // Files that other programs change, or that are not open.
  const watcher = vscode.workspace.createFileSystemWatcher("**/{*.taro,*.luau,*.lua,.luaurc}");
  const fileChanged = (uri) => {
    for (const directory of states.keys()) {
      if (!path.relative(directory, uri.fsPath).startsWith("..")) {
        schedule(directory);
      }
    }
  };

  context.subscriptions.push(
    vscode.workspace.onDidOpenTextDocument(changed),
    vscode.workspace.onDidSaveTextDocument(changed),
    vscode.workspace.onDidChangeTextDocument(({ document, contentChanges }) => {
      if (contentChanges.length > 0 && when(document) === "onType") {
        changed(document);
      }
    }),
    vscode.workspace.onDidCloseTextDocument((document) => {
      const directory = directoryOf(document);
      if (states.has(directory)) {
        schedule(directory);
      }
    }),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration("taro.command") || event.affectsConfiguration("taro.check")) {
        checkAll();
      }
    }),
    watcher,
    watcher.onDidCreate(fileChanged),
    watcher.onDidChange(fileChanged),
    watcher.onDidDelete(fileChanged),
    {
      dispose() {
        for (const state of states.values()) {
          stop(state);
          state.collection.dispose();
        }
        states.clear();
      },
    },
  );
  checkAll();
}

module.exports = { registerDiagnostics };
