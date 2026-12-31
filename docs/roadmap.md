# Roadmap

Taro compiles to typed Luau, runs scripts and tasks, as [Babashka](https://babashka.org) does for Clojure, and ships a core library. Next come evaluating code from an editor, and projects and libraries.

This page groups the planned work into phases and links each piece to its issue. Work is tracked in [issues](https://github.com/fino-run/taro/issues). Phases 3 and 5 do not depend on each other.

## Where Taro stands (0.2.0)

| Area | State |
| --- | --- |
| Language | Most Fennel forms, macros, pattern matching, strict Luau types. See [fennel.md](fennel.md) |
| Binary | One `taro` executable for Linux, macOS and Windows, built on [Lune](https://github.com/lune-org/lune) |
| Startup | About 21 ms for `taro hello.taro`, of which Lune itself takes about 18 ms. Babashka quotes about 17 ms |
| Runtime libraries | Lune's `fs`, `process`, `net`, `serde` (JSON, YAML, TOML), `regex`, `datetime` and `stdio` without `require`, and its `task` with one. Taro's `@taro/core`, `@taro/test`, `@taro/script` and `@taro/task` |
| Tools | `taro file.taro`, `-e`, the REPL, `build`, `check`, `fmt`, `test`, `task`, a VS Code extension for highlighting and formatting |
| Missing | Evaluating code from an editor, project setup, dependencies |

## Phases

| Phase | State |
| --- | --- |
| 1. Scripting basics | Done: shebang lines ([#88](https://github.com/fino-run/taro/issues/88)), `taro -e` ([#89](https://github.com/fino-run/taro/issues/89)), `taro check` with `@lune/*` requires ([#90](https://github.com/fino-run/taro/issues/90)) |
| 2. Tests and a core library | Done: `taro test` ([#91](https://github.com/fino-run/taro/issues/91)), `@taro/core` ([#92](https://github.com/fino-run/taro/issues/92)) |
| 3. REPL and editors | Next |
| 4. Everyday scripting | Done: run files by default ([#102](https://github.com/fino-run/taro/issues/102)), scripting mode ([#95](https://github.com/fino-run/taro/issues/95)), task runner ([#96](https://github.com/fino-run/taro/issues/96)) |
| 5. Projects and libraries | Next |
| 6. Roblox | Parked until the runtime is decided |

### 3. REPL and editors

What lets an editor evaluate code. The protocol needs the commands.

| Issue | Work |
| --- | --- |
| [#93](https://github.com/fino-run/taro/issues/93) | REPL commands, such as `,doc`, `,reload`, `,complete` and `,compile` |
| [#94](https://github.com/fino-run/taro/issues/94) | A machine-readable REPL protocol, used by the VS Code extension |

### 5. Projects and libraries

What a project of several files needs, and a library that others use.

| Issue | Work |
| --- | --- |
| [#103](https://github.com/fino-run/taro/issues/103) | `taro new`, to create an application or a library |
| [#111](https://github.com/fino-run/taro/issues/111) | Libraries through `.luaurc` aliases to a local copy. Fetching packages comes after the runtime decision |
| [#109](https://github.com/fino-run/taro/issues/109) | `taro fmt`: two-space bodies for `def*` and `with-*` macros |
| [#125](https://github.com/fino-run/taro/issues/125) | One way to read a script's arguments, run or built |

### 6. Roblox

| Issue | Work |
| --- | --- |
| [#97](https://github.com/fino-run/taro/issues/97) | Watch builds for [Rojo](https://rojo.space), Roblox types in `taro check`, an example project |

### Later

Not yet filed:

- Editor diagnostics from `taro check`, then a language server
- `taro doc`, to generate documentation from docstrings
- A Luau → Taro converter, like Fennel's antifennel

## Decided

| Decision | Outcome |
| --- | --- |
| What `taro file.taro` does | Runs the file, as `fennel file.fnl` and `bb file.clj` do. `taro -c file.taro` prints the compiled Luau, `taro` alone starts the REPL, and the subcommands stay, winning over a file of the same name. A breaking change, released as 0.2.0 ([#102](https://github.com/fino-run/taro/issues/102)) |
| Core library style | Clojure-style names, function first and collection last. Eager and table-based: no lazy sequences or persistent structures. Required as `@taro/core` ([#92](https://github.com/fino-run/taro/issues/92)) |
| One binary or two | One. Scripting features are in `taro` |
| REPL protocol | JSON lines on standard input and output, not Fennel's protocol or nREPL ([#94](https://github.com/fino-run/taro/issues/94)) |

## Open decisions

| Decision | Options | State |
| --- | --- | --- |
| Runtime | Stay on Lune, or move to [Lute](https://github.com/luau-lang/lute) or [fino](https://github.com/joshrotenberg/fino) | Lune for now. The compiler is plain Luau and does not depend on it, so another host stays possible |
| Roblox | Whether and when to build the Rojo workflow ([#97](https://github.com/fino-run/taro/issues/97)) | Waits on the runtime |

## Background

The phases come from comparing Taro with three neighbors:

- **Babashka:** fast startup and one binary, many built-in libraries, tasks, `-e` with line input and output, an editor-connected REPL. Lune supplies most of the runtime side.
- **The Fennel ecosystem:** Fennel spread through programs that embed Lua and through editor evaluation (Conjure, nfnl). Its community core libraries split up and were abandoned, so Taro ships one. fennel-test and the REPL commands are designs worth following.
- **Lune and Lute:** Lune is mature for scripting and is what Taro ships on. Lute is Roblox's runtime, with a standard library written in Luau and its own test runner, formatter and linter; worth watching as a second host.
