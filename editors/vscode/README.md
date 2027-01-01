# Taro for VS Code

Syntax highlighting, errors, formatting, evaluation, bracket matching and comment toggling for [Taro](https://github.com/fino-run/taro) `.taro` files in [VS Code](https://code.visualstudio.com).

## Install

The extension is not on the Marketplace yet. Install it from a checkout of the Taro repository, either way:

- Copy or link this folder into your extensions directory and restart VS Code:

  ```sh
  ln -s "$PWD/editors/vscode" ~/.vscode/extensions/taro
  ```

- Or build a `.vsix` package and install it:

  ```sh
  cd editors/vscode
  npx @vscode/vsce package
  code --install-extension taro-*.vsix
  ```

## Errors

What [`taro check`](https://github.com/fino-run/taro/blob/main/docs/reference.md#command-line) finds in the open `.taro` files shows in the editor and in the Problems panel while you type: compile errors, type errors and lints. It needs `luau-analyze` on PATH, as `taro check` does, and a Taro later than 0.3.0.

| `taro.check` | When |
| --- | --- |
| `"onType"`, the default | A quarter of a second after a change, and when a file is opened, saved or changed by another program |
| `"onSave"` | When a file is opened, saved or changed by another program |
| `"off"` | Never |

- The open files of a workspace folder are checked together, with their text in the editor, saved or not. The modules they require are checked too, as saved if they are not open.
- A change stops a check that is running and starts another.
- The compiler stops at the first error in a file, so a bracket that is not closed hides what follows it. A file that requires one with such an error keeps the type errors it had.
- A check that does not end in a minute is stopped.
- Checking runs the macros of the files. In a folder that is not trusted, VS Code turns the extension off, so nothing runs.
- If a check cannot run, a message says why once, and it is in the Taro output channel.

## Formatting

Format Document (and format on save, with `editor.formatOnSave`) runs `taro fmt -` on the document. The `taro.command` setting names the command line, as an array; the default is `["taro"]`, an installed release. From a checkout:

```json
{ "taro.command": ["lune", "run", "/path/to/taro/cli.luau"] }
```

The command runs in the document's workspace folder. If the document does not parse, the formatter's error, such as `stdin:3:1: unclosed list, expected )`, is shown and the document is left as it is.

## Evaluating code

| Command | Key | Evaluates |
| --- | --- | --- |
| Taro: Evaluate Selection or Form | Ctrl+Enter | The selection, or the form that ends at, starts at or holds the cursor. Between top-level forms, the one before |
| Taro: Evaluate Top-Level Form | Alt+Enter | The top-level form at the cursor |
| Taro: Evaluate File | | The whole file |
| Taro: Restart Session | | Nothing: it stops the session, and with it a program that does not end |

The result is shown after the code, and an error at the end of its line, until the document changes or its tab is hidden. Both are also in the status bar for a moment, and in the Taro output channel with what the code prints. The code runs in a REPL session, `taro repl --json` with the command line of `taro.command`, started in the workspace folder by the first evaluation: a name defined by one evaluation is there for the next. Relative requires start from the file, and errors give positions in it. This needs a Taro later than 0.2.0.

## What it highlights

| Source | Scope |
| --- | --- |
| `fn`, `local`, `var`, `macro`, `type-alias`, `export-type` and the name they define | `storage.type.*`, `entity.name.*`, `variable.other.definition` |
| Special forms at the head of a list: `if`, `let`, `each`, `case`, ... | `keyword.control` |
| Operators at the head of a list: `+`, `..`, `=`, `->`, `.`, `:`, ... | `keyword.operator` |
| The function called by a list, with [Luau](https://luau.org) builtins and library functions marked | `entity.name.function.call`, `support.function.*` |
| Type annotations: `x: number`, `[{: x}: Point]`, `-> string` | `entity.name.type` |
| Keyword strings `:name`, strings and escapes, invalid escapes such as `\q` | `constant.other.keyword`, `string.quoted.double`, `constant.character.escape`, `invalid.illegal` |
| Numbers, `true`, `false`, `nil`, `...`, `self` | `constant.numeric`, `constant.language`, `variable.language` |
| `@native`, `&`, `&as`, `&into`, `&until`, quote and unquote | `storage.modifier.attribute`, `keyword.other`, `keyword.operator.macro` |
| `#` before a hash function, and its arguments `$`, `$1` to `$9`, `$...` | `keyword.operator.macro`, `variable.parameter.hash` |
| `; comments` | `comment.line.semicolon` |

The grammar is a [TextMate grammar](https://macromates.com/manual/en/language_grammars), `syntaxes/taro.tmLanguage.json`, so editors that read TextMate grammars, such as [Sublime Text](https://www.sublimetext.com), can use it too.

## Tests

`npm ci && npm test` runs the formatter, a check and a session through the repository's `cli.luau`, when [`lune`](https://github.com/lune-org/lune) is installed, and tokenizes example forms with [`vscode-textmate`](https://github.com/microsoft/vscode-textmate), the engine VS Code uses, and checks their scopes. It also checks that every `.taro` file under `examples/` and `bench/`, and every Taro block in the docs, tokenizes with no invalid token and every bracket closed. `./scripts/test.sh` runs these tests when `npm` is installed.
