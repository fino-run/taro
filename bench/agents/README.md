# How well agents write Taro

A benchmark of coding agents. An agent gets a small scripting task, the language's documentation and a command to run its program. Hidden tests then score the program it wrote first and the one it finished with. The same tasks run in Python, so that a number for Taro has something beside it. [results.md](results.md) has the results.

```sh
python3 bench/agents/run.py run --model haiku          # every task, Taro and Python, 2 attempts each
python3 bench/agents/run.py run --model haiku --tasks orders,deps --langs taro --attempts 1
python3 bench/agents/run.py run --model haiku --langs taro,taro-guide --attempts 4   # the reference against the guide
python3 bench/agents/run.py selftest                   # no model: checks the tasks and the scoring
```

`run` measures the Taro of this checkout. It needs `lune`, `luau-analyze`, Lune's types from `lune setup`, and a signed-in [`claude`](https://code.claude.com/docs/en/overview). It uses that account's limits. Each attempt is one agent in a directory of its own. Results go to `bench/out/agents/<time>/`, which git ignores: `report.md`, `results.json`, every program, and every command with its output.

## Method

**Tasks.** Each file in `tasks/` has the text the agent reads, one example with its output, a reference solution in Python, and the hidden cases. A program reads files and arguments, prints its output, and passes when every case has the right output and exit code. Newlines at the end of the output do not count. Mistakes may go to standard error: no task names a stream. Names of files in a case must differ in more than case, because a Mac's disk does not tell them apart. Nothing in a task names a language. When programs fail a case in the same way in both languages, suspect the task first.

**What an agent gets.** The same prompt in every language, with the task, the example's files and one command.

| `--langs` | Command | Documentation |
| --- | --- | --- |
| `taro` | `./taro` | [`docs/reference.md`](../../docs/reference.md), to be read whole |
| `taro-guide` | `./taro` | [`docs/guide.md`](../../docs/guide.md), to be read whole, and the reference to look things up in |
| `python` | `./python` | None. Models know it |

`taro` and `python` run by default.

**Budget.** 20 commands for each attempt and 20 seconds for each command, in every language. The command is a wrapper that counts, and that keeps the program as it was at each call.

**Scores.**

| Score | Meaning |
| --- | --- |
| First draft | The program as it was the first time the agent ran or checked it |
| Final | The program at the end |
| Versions | How many different programs the agent ran or checked |
| Passes `check` | Taro only: `taro check` accepts the program |

A rate comes with its 95% Wilson interval. The difference between two languages comes from resampling whole tasks, since two attempts at one task are not independent.

**Hidden tests.** Agents work in a temporary directory outside the repository, with no path to the tasks. `run` starts `claude` without the account's settings, memory or servers, and allows it its file tools there and the commands that the prompt names. `score` reads the transcripts and lists every command that names a path outside the directory. Where something else runs the agents and keeps no transcripts, move the tasks off the machine, or encrypt them, until the last agent has finished.

**Held-out tasks.** A change made because of these tasks will look better on them than it is. `--task-dir` runs tasks kept somewhere else, which nobody reads while changing Taro.

## Without the `claude` command

`prepare` writes the directories and prompts, something else runs the agents, and `score` does the rest:

```sh
python3 bench/agents/run.py prepare out/round --attempts 2
# run one agent for each line of out/round/attempts.jsonl, with its prompt
python3 bench/agents/run.py score out/round
```
