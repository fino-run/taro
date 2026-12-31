// The commands that evaluate code: one Taro session for each workspace folder, with each result
// shown after its form and in the Taro output channel.
const path = require("node:path");
const vscode = require("vscode");
const { formAt, topLevelFormAt } = require("./forms");
const { Session } = require("./session");

const shownLength = 120;

/**
 * @param {vscode.ExtensionContext} context
 * @param {vscode.OutputChannel} output
 * @param {(document: vscode.TextDocument) => string | undefined} directoryOf Where to run `taro`.
 */
function registerEvaluation(context, output, directoryOf) {
  /** @type {Map<string | undefined, Session>} */
  const sessions = new Map();
  const decorations = Object.fromEntries(["result", "error"].map((kind) => [kind,
    vscode.window.createTextEditorDecorationType({
      rangeBehavior: vscode.DecorationRangeBehavior.ClosedClosed,
      after: {
        margin: "0 0 0 1em",
        color: new vscode.ThemeColor(kind === "error" ? "errorForeground" : "editorCodeLens.foreground"),
      },
    })]));

  function clear(editor) {
    for (const decoration of Object.values(decorations)) {
      editor.setDecorations(decoration, []);
    }
  }

  /** `text` on one line, cut to a length that can be read. */
  function brief(text) {
    const line = text.slice(0, 2 * shownLength).replace(/\s+/g, " ");
    return line.length > shownLength ? `${line.slice(0, shownLength)}…` : line;
  }

  function show(editor, position, kind, text) {
    clear(editor);
    editor.setDecorations(decorations[kind], [{
      range: new vscode.Range(position, position),
      hoverMessage: new vscode.MarkdownString().appendCodeblock(text, "text"),
      renderOptions: { after: { contentText: brief(text) } },
    }]);
  }

  function sessionFor(document) {
    const cwd = directoryOf(document);
    let session = sessions.get(cwd);
    if (!session || session.closed) {
      session = new Session(vscode.workspace.getConfiguration("taro", document).get("command", ["taro"]), { cwd });
      sessions.set(cwd, session);
    }
    return { session, cwd };
  }

  async function evaluate(editor, range) {
    const { document } = editor;
    const { version } = document;
    let kind = "result";
    let text;
    let printed = "";
    const code = document.getText(range);
    let position = document.positionAt(document.offsetAt(range.start) + code.trimEnd().length);
    try {
      const { session, cwd } = sessionFor(document);
      const name = document.uri.scheme === "file"
        ? path.relative(cwd ?? process.cwd(), document.uri.fsPath).split(path.sep).join("/") : undefined;
      const before = document.lineAt(range.start.line).text.slice(0, range.start.character);
      const reply = await vscode.window.withProgress(
        { location: vscode.ProgressLocation.Window, title: "Taro: evaluating" },
        () => session.request({
          op: "eval",
          code,
          // Columns count bytes of UTF-8.
          line: range.start.line + 1,
          column: Buffer.byteLength(before, "utf8") + 1,
          file: name,
        }),
      );
      printed = (reply.out ?? "") + (reply.err ?? "");
      if (reply.error) {
        const { message, file, line, column } = reply.error;
        kind = "error";
        // Without a name, the line can be of another document.
        const inDocument = name === undefined
          ? file === "repl" && line > range.start.line && line <= range.end.line + 1
          : file === name && line <= document.lineCount;
        if (inDocument) {
          position = document.lineAt(line - 1).range.end;
        }
        const place = [file, line, column].filter((part) => part !== undefined);
        text = place.length > 0 ? `${place.join(":")}: ${message}` : message;
      } else {
        text = `=> ${reply.values.join(" ") || "nil"}`;
      }
    } catch (error) {
      kind = "error";
      text = error.message;
    }
    if (printed) {
      output.append(printed.endsWith("\n") ? printed : `${printed}\n`);
      output.show(true);
    }
    output.appendLine(text);
    // Also in the status bar, since the place after the code can be out of view.
    vscode.window.setStatusBarMessage(`Taro: ${brief(text)}`, 5000);
    if (document.version === version) {
      show(editor, position, kind, text);
    }
  }

  function rangeOf(document, form) {
    return form && new vscode.Range(document.positionAt(form.start), document.positionAt(form.end));
  }

  function register(name, find) {
    context.subscriptions.push(vscode.commands.registerTextEditorCommand(name, (editor) => {
      const range = find(editor.document, editor.selection);
      return range && evaluate(editor, range);
    }));
  }

  register("taro.evaluate", (document, selection) => (selection.isEmpty
    ? rangeOf(document, formAt(document.getText(), document.offsetAt(selection.active)))
    : new vscode.Range(selection.start, selection.end)));
  register("taro.evaluateTopLevelForm", (document, selection) =>
    rangeOf(document, topLevelFormAt(document.getText(), document.offsetAt(selection.active))));
  register("taro.evaluateFile", (document) =>
    new vscode.Range(document.positionAt(0), document.positionAt(document.getText().length)));

  function stop() {
    for (const session of sessions.values()) {
      session.dispose();
    }
    sessions.clear();
  }

  context.subscriptions.push(
    vscode.commands.registerCommand("taro.restartSession", () => {
      stop();
      vscode.window.visibleTextEditors.forEach(clear);
    }),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration("taro.command")) {
        stop();
      }
    }),
    // A result stays until the document changes.
    vscode.workspace.onDidChangeTextDocument(({ document, contentChanges }) => {
      if (contentChanges.length > 0) {
        vscode.window.visibleTextEditors.filter((editor) => editor.document === document).forEach(clear);
      }
    }),
    ...Object.values(decorations),
    { dispose: stop },
  );
}

module.exports = { registerEvaluation };
