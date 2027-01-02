#!/usr/bin/env sh
# Run every check that CI runs.
set -eu
cd "$(dirname "$0")/.."
# TEMPORARY (#311): finds what hangs on Windows, then fails.
case "$(uname -s)" in MINGW* | MSYS*) "${PYTHON:-python3}" tests/windows_probe.py; exit 1 ;; esac
luau-analyze src/*.luau
luau tests/unit.luau
luau tests/programs/run.luau
luau tests/programs/mistakes.luau
"${PYTHON:-python3}" tests/codegen.py
"${PYTHON:-python3}" tests/cli.py
lune run cli.luau check tests/lib tasks.taro
lune run cli.luau test tests/lib
lune run tests/docs.luau
lune run tests/format.luau
sh tests/commit-msg.sh
if command -v npm >/dev/null 2>&1; then
	(cd editors/vscode && npm ci --silent && npm test --silent)
else
	echo "Skipping the editors/vscode grammar tests: npm is not installed"
fi
