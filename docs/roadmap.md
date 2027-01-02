# Roadmap

The plan for Taro, in order, with the issue for each piece. The aim of the next steps is a Lisp that coding agents write well, which also means clearer errors and better tools for people.

Each step stands where it does because of what it needs or what it tells the steps after it. To change the plan, change this page in a pull request. Work is tracked in [issues](https://github.com/fino-run/taro/issues).

## Done

On `main`. The latest release is [0.3.0](https://github.com/fino-run/taro/releases/tag/v0.3.0). [CHANGELOG.md](../CHANGELOG.md) has the details.

| Area | What there is |
| --- | --- |
| Language | Most Fennel forms, macros, pattern matching, strict Luau types, functions on types. See [fennel.md](fennel.md) |
| Scripts | `taro file.taro` ([#102](https://github.com/fino-run/taro/issues/102)), `-e` ([#89](https://github.com/fino-run/taro/issues/89)), `-i` and `-o` ([#95](https://github.com/fino-run/taro/issues/95)), tasks ([#96](https://github.com/fino-run/taro/issues/96)), one executable for Linux, macOS and Windows, built on [Lune](https://github.com/lune-org/lune). Scripts run with Luau's fast built-in calls and native code ([#177](https://github.com/fino-run/taro/issues/177)) |
| Libraries | `@taro/core` ([#92](https://github.com/fino-run/taro/issues/92)), schemas that give a type, a validator, JSON Schema and random values ([#210](https://github.com/fino-run/taro/issues/210)), `@taro/script`, `@taro/task`, libraries of others through `.luaurc` ([#111](https://github.com/fino-run/taro/issues/111)) |
| Typed modules | `taro add mcp` from an MCP server, `taro add api` from an OpenAPI description, with files and lists of several pages ([#216](https://github.com/fino-run/taro/issues/216), still open) |
| Tests | `taro test` ([#91](https://github.com/fino-run/taro/issues/91)), and `taro test --auto`, which makes tests from function types ([#211](https://github.com/fino-run/taro/issues/211)) |
| Tools | `check` ([#90](https://github.com/fino-run/taro/issues/90)), `fmt`, `build`, `new` ([#103](https://github.com/fino-run/taro/issues/103)), the REPL and its commands ([#93](https://github.com/fino-run/taro/issues/93)), a REPL protocol in JSON and evaluation in VS Code ([#94](https://github.com/fino-run/taro/issues/94)), the result of `check` in JSON and errors in VS Code while typing (first step of [#213](https://github.com/fino-run/taro/issues/213)), every compile error of a file at once and `taro guide` ([#214](https://github.com/fino-run/taro/issues/214), still open) |

## In work

| Issue | Work | Why now |
| --- | --- | --- |
| [#268](https://github.com/fino-run/taro/issues/268) | Check the compiler with generated programs, and changes that must keep their result | Every later step rests on the compiler. It needs nothing first |
| [#269](https://github.com/fino-run/taro/issues/269) | Measure which of Taro's tools help an agent write programs | Its result can change the order of steps 2 to 4 |

## Next, in order

| | Issue | Work | Why here |
| --- | --- | --- | --- |
| 1 | [#214](https://github.com/fino-run/taro/issues/214) | Measure the [one-page guide](guide.md) with small models. The guide, `taro guide` and every error of a file at once are done | Shows what the page lacks for a small model. `taro new` sends every agent to it |
| 2 | [#270](https://github.com/fino-run/taro/issues/270) | Check code and describe functions over `taro repl --json` | Uses the form of errors from [#213](https://github.com/fino-run/taro/issues/213) |
| 3 | [#271](https://github.com/fino-run/taro/issues/271) | Contracts: rules between arguments and on results, for `test --auto` | Settles what a test report says, before step 4 makes it a library |
| 4 | [#272](https://github.com/fino-run/taro/issues/272) | The `test --auto` engine, called from Taro code and the REPL | After steps 2 and 3, whose forms it uses |
| 5 | [#213](https://github.com/fino-run/taro/issues/213) | The rest of the language server: definitions, hover, rename | Uses every error of a file, from [#214](https://github.com/fino-run/taro/issues/214). Lune cannot read its messages without a relay, and fino can, so it may move after step 6 |
| 6 | [#215](https://github.com/fino-run/taro/issues/215) | Taro on [fino](https://github.com/joshrotenberg/fino): `.taro` files run there directly, then `taro` itself with the type checker inside | Waits for fino 0.1.0 |
| 7 | [#217](https://github.com/fino-run/taro/issues/217), [#218](https://github.com/fino-run/taro/issues/218) | Scripts that continue after a crash, and a list of what a script can touch, designed together | Both need to know what each outside call is. Whether it is safe to repeat decides how a script continues. The proofs need nothing first, and the rest runs on fino |
| 8 | [#238](https://github.com/fino-run/taro/issues/238) | The compiler in Taro, one file at a time | [#268](https://github.com/fino-run/taro/issues/268) can compare the two compilers. After [#214](https://github.com/fino-run/taro/issues/214), which changed how the compiler reports errors |
| 9 | [#212](https://github.com/fino-run/taro/issues/212) | Small programs with nothing to install, then native code from typed modules | Last. Native code has to give the same results as the compiler does today, and [#268](https://github.com/fino-run/taro/issues/268) can check that. Whether small programs are built by Taro or fino is open |

At any time:

- The items of `icollect` and `collect` in `check` ([#192](https://github.com/fino-run/taro/issues/192)), which has no safe fix yet
- Retries and sign-in for typed modules ([#216](https://github.com/fino-run/taro/issues/216)). Sign-in waits for a decision on whether Taro stores logins

For step 7, no new syntax for effects until two or three real scripts show what it has to say.

Parked: [Rojo](https://rojo.space) builds and Roblox types ([#97](https://github.com/fino-run/taro/issues/97)). Roblox is not a focus.

## Ideas

Without an issue, in no order. An idea gets an issue when a step above needs it or a program does.

- A form that declares an effect, with what it may touch and whether it can be repeated, after step 7
- Trial copies of a REPL session, to try a definition before keeping it
- Generated sequences of calls with state, as `test --auto` does for single calls
- Forms as a public data format, to read, change and check code from a program
- Fetching packages
- `taro doc`, to generate documentation from docstrings
- A Luau to Taro converter, like Fennel's antifennel

## Decided

| Decision | Outcome |
| --- | --- |
| What `taro file.taro` does | Runs the file, as `fennel file.fnl` and `bb file.clj` do. `taro -c file.taro` prints the compiled Luau, `taro` alone starts the REPL, and the subcommands stay, winning over a file of the same name. A breaking change, released as 0.2.0 ([#102](https://github.com/fino-run/taro/issues/102)) |
| Core library style | Clojure-style names, function first and collection last. Eager and table-based: no lazy sequences or persistent structures. Required as `@taro/core` ([#92](https://github.com/fino-run/taro/issues/92)) |
| One binary or two | One. Scripting features are in `taro` |
| REPL protocol | JSON lines on standard input and output, not Fennel's protocol or nREPL ([#94](https://github.com/fino-run/taro/issues/94)) |
| Limits on a script | Taro lists what a script can touch. The runtime enforces it ([#218](https://github.com/fino-run/taro/issues/218)) |
| Runtime | Lune today, with a move to fino planned ([#215](https://github.com/fino-run/taro/issues/215)). The compiler is plain Luau and depends on neither |

Open: when to drop the Lune build. That is decided when the tests pass on fino ([#215](https://github.com/fino-run/taro/issues/215)).

## Background

Taro takes from two neighbors:

- **[Babashka](https://babashka.org):** fast startup and one binary, many built-in libraries, tasks, `-e` with line input and output, an editor-connected REPL.
- **The Fennel ecosystem:** Fennel spread through programs that embed Lua and through editor evaluation (Conjure, nfnl). Its community core libraries split up and were abandoned, so Taro ships one.
