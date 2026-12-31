--!strict
-- The files that `taro new` writes: a project that runs, checks and tests as it stands.

export type File = { path: string, text: string }

-- As in this repository's rokit.toml: the tests compare them.
local luau, lune = "0.749", "0.10.4"

local app: {[string]: string} = {
	["src/main.taro"] = [[
(local greeting (require :./greeting))

(print (greeting.greet "world"))
]],
	["src/greeting.taro"] = [[
(local M {})

(fn M.greet [name: string] -> string
  "A greeting for `name`."
  (.. "Hello, " name "!"))

M
]],
	["tests/greeting_test.taro"] = [[
(import-macros :@taro/test)
(local greeting (require :../src/greeting))

(deftest greet
  (assert-eq "Hello, Ana!" (greeting.greet "Ana")))
]],
}

local lib: {[string]: string} = {
	["src/init.taro"] = [[
(local M {})

(fn M.double [n: number] -> number
  "Twice `n`."
  (* n 2))

M
]],
	["tests/init_test.taro"] = [[
(import-macros :@taro/test)
(local lib (require :../src))

(deftest double
  (assert-eq 4 (lib.double 2)))
]],
}

local shared: {[string]: string} = {
	["tasks.taro"] = [[
; `taro tasks` lists these tasks, and `taro task check` runs one, from any directory of the project.

(local root {:cwd (task-root)})

(task :types "Check types"
  (sh! "taro" "check" "src" "tests" "tasks.taro" root))

(task :format "Check formatting; `taro fmt src tests tasks.taro` fixes it"
  (sh! "taro" "fmt" "--check" "src" "tests" "tasks.taro" root))

(task :test "Run the tests"
  (sh! "taro" "test" "tests" root))

(task :check {:depends [:types :format :test]} "Run every check, as CI does")

(task :build "Compile src to Luau in out"
  (sh! "taro" "build" "src" "-o" "out" root))
]],
	["rokit.toml"] = [[
# The project's tools. Install them with `rokit install`.
[tools]
taro = "fino-run/taro@{taro}"
lune = "lune-org/lune@{lune}"
luau = "luau-lang/luau@{luau}"
]],
	[".gitignore"] = [[
/out/
# Left behind only if `taro check` is interrupted
.taro-check/
]],
	[".gitattributes"] = [[
# `taro fmt --check` reports the CRLF line endings that Git can write on Windows.
* text=auto eol=lf
]],
	[".github/workflows/test.yml"] = [[
name: test

on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          submodules: true
      - name: Install the versions in rokit.toml
        run: |
          version() { sed -n "s/^$1 = \".*@\(.*\)\"/\1/p" rokit.toml; }
          fetch() {
            curl -sSfL -o "$RUNNER_TEMP/tool.zip" "https://github.com/$1"
            unzip -q -o "$RUNNER_TEMP/tool.zip" -d "$RUNNER_TEMP/bin"
          }
          TARO=$(version taro)
          LUNE=$(version lune)
          LUAU=$(version luau)
          fetch "fino-run/taro/releases/download/v$TARO/taro-$TARO-linux-x86_64.zip"
          fetch "lune-org/lune/releases/download/v$LUNE/lune-$LUNE-linux-x86_64.zip"
          fetch "luau-lang/luau/releases/download/$LUAU/luau-ubuntu.zip"
          chmod +x "$RUNNER_TEMP/bin"/*
          echo "$RUNNER_TEMP/bin" >> "$GITHUB_PATH"
      - run: taro task check
]],
	["README.md"] = [[
# {name}

{summary}

## Setup

[Rokit](https://github.com/rojo-rbx/rokit) installs the tools that `rokit.toml` pins:

```sh
rokit install
```

`taro check` also needs `luau-analyze` on your PATH. Rokit does not install it: take it from the [Luau {luau} release](https://github.com/luau-lang/luau/releases/tag/{luau}).

{use}## Commands

| Command | Effect |
| --- | --- |
{commands}| `taro task check` | Check types and formatting, and run the tests |
| `taro test tests` | Run the tests |
| `taro fmt src tests tasks.taro` | Format the source |
| `taro task build` | Compile `src` to Luau in `out` |
]],
	["AGENTS.md"] = [[
# Agent instructions

This project is written in [Taro](https://github.com/fino-run/taro) {taro}, a Lisp that compiles to strict-typed Luau. The [language reference]({docs}/reference.md) describes all of it: read it before writing Taro, and do not guess syntax from Fennel, Clojure or Luau.

## The loop

| Step | Command |
| --- | --- |
| Try a form | `taro -e '(+ 1 2)'` |
| Run a file | `taro path/to/file.taro` |
| Type-check | `taro check src tests tasks.taro` |
| Format | `taro fmt src tests tasks.taro` |
| Test | `taro test tests` |
| Everything CI runs | `taro task check` |

## When a guess fails

- [Coming from Fennel, Clojure or Luau]({docs}/reference.md#coming-from-fennel-clojure-or-luau) lists guesses that fail, or that compile to something else.
- [Writing code that passes `check`]({docs}/reference.md#writing-code-that-passes-check) lists type errors in code that runs, with fixes.
- `fs`, `process`, `net`, `serde`, `stdio`, `regex` and `datetime` are [Lune](https://lune-org.github.io/docs)'s libraries and need no `require`.
- `(require :@taro/core)` has functions for arrays, tables and strings, and `(require :@taro/script)` runs other programs.
]],
}

local appUse: {[string]: string} = {
	summary = "An application written in [Taro](https://github.com/fino-run/taro).",
	use = "",
	commands = "| `taro src/main.taro` | Run the application |\n",
}
local libUse: {[string]: string} = {
	summary = "A library written in [Taro](https://github.com/fino-run/taro).",
	use = [[
## Use

Copy the library into a project, for example as a Git submodule in `vendor/{name}`, and give it an alias in the project's `.luaurc`:

```json
{ "aliases": { "{name}": "./vendor/{name}/src" } }
```

```clojure
(local lib (require :@{name}))
(print (lib.double 2))
```

]],
	commands = "",
}

-- The files of a project, in order of their paths.
local function files(name: string, kind: "app" | "lib", taro: string): {File}
	local values: {[string]: string} = {
		name = name,
		taro = taro,
		lune = lune,
		luau = luau,
		docs = "https://github.com/fino-run/taro/blob/v" .. taro .. "/docs",
	}
	local function fill(text: string): string
		return (text:gsub("{(%l+)}", values))
	end
	for key, text in if kind == "app" then appUse else libUse do
		values[key] = fill(text)
	end
	local found: {File} = {}
	for _, templates in { if kind == "app" then app else lib, shared } do
		for path, text in templates do
			table.insert(found, { path = path, text = fill(text) })
		end
	end
	table.sort(found, function(a: File, b: File): boolean
		return a.path < b.path
	end)
	return found
end

return { files = files }
