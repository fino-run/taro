// Formats .taro documents through `taro fmt -`, shows what `taro check --json` finds in them, and
// evaluates code through `taro repl --json`.
const path = require("node:path");
const vscode = require("vscode");
const { registerDiagnostics } = require("./diagnostics");
const { registerEvaluation } = require("./evaluate");
const { runFormatter } = require("./run");

/** The directory `taro` runs in for a document: its workspace folder, or else its own. */
function directoryOf(document) {
  const folder = vscode.workspace.getWorkspaceFolder(document.uri);
  if (folder) {
    return folder.uri.fsPath;
  }
  return document.uri.scheme === "file" ? path.dirname(document.uri.fsPath) : undefined;
}

function activate(context) {
  const output = vscode.window.createOutputChannel("Taro");
  context.subscriptions.push(output);
  registerDiagnostics(context, output, directoryOf);
  registerEvaluation(context, output, directoryOf);
  context.subscriptions.push(
    vscode.languages.registerDocumentFormattingEditProvider("taro", {
      async provideDocumentFormattingEdits(document) {
        const command = vscode.workspace.getConfiguration("taro", document).get("command", ["taro"]);
        const text = document.getText();
        try {
          const formatted = await runFormatter(command, text, { cwd: directoryOf(document) });
          if (formatted === text) {
            return [];
          }
          const whole = new vscode.Range(document.positionAt(0), document.positionAt(text.length));
          return [vscode.TextEdit.replace(whole, formatted)];
        } catch (error) {
          output.appendLine(error.message);
          vscode.window.showErrorMessage(`Taro: ${error.message}`);
          return [];
        }
      },
    }),
  );
}

function deactivate() {}

module.exports = { activate, deactivate };
