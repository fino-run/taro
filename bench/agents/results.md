# Results

## Trial of the guide, January 1, 2027: a large model

[`docs/guide.md`](../../docs/guide.md) in its first form, with the reference beside it to look things up in (`--langs taro-guide`). Taro 8272bee with the page added, the 12 tasks of `tasks/`, 1 attempt each, by subagents of one session as in round 1. One large Claude model.

| | Taro with the guide |
| --- | --- |
| First draft runs right | 11 of 12 (65 to 99%) |
| First draft runs right and passes `check` | 10 of 12 (55 to 95%) |
| Final runs right and passes `check` | 12 of 12 (76 to 100%) |

- **A large model writes these programs from the page.** It is 8 KB, and the reference 121 KB. No transcripts were kept, so how often an agent looked something up in the reference is not known. This is no comparison of the two: no agent had the reference alone, and 12 attempts show only large differences.
- **Both mistakes come from this page.** One draft named a local `length`, which is the name of a form. One declared `-> (values)` on a function that ends in a loop, as the page said to, and `check` rejects that ([#294](https://github.com/fino-run/taro/issues/294)). The page now says what to do in both cases, so these tasks no longer test it there.
- **Small models are still to do.** `run --model haiku --langs taro,taro-guide` compares the guide with the reference in one round.

## Round 2, January 1, 2027: a small model

Setup A of [#269](https://github.com/fino-run/taro/issues/269), as in round 1, with Claude Haiku 5.5 and `run.py run --model haiku` on a Mac. Taro d517d36, 48 agents: the 12 tasks of `tasks/`, 2 attempts each in Taro and in Python.

| | Taro | Python |
| --- | --- | --- |
| First draft runs right | 16 of 24 (47 to 82%) | 22 of 24 (74 to 98%) |
| Final runs right | 23 of 24 (80 to 99%) | 22 of 24 (74 to 98%) |
| First draft runs right and passes `check` | 10 of 24 (24 to 61%) | |
| The same, with the compiler of 945c2c9 | 12 of 24 (31 to 69%) | |
| Final runs right and passes `check` | 23 of 24 (80 to 99%) | |
| Versions, median | 2 | 1 |
| Commands, median | 4 | 1 |
| Model calls, median | 9 | 5 |
| Output tokens, median | 24,600 | 7,600 |
| Input tokens with cache, median | 469,000 | 63,000 |
| Time, median | 110 s | 33 s |

Taro less Python is -25 points for the first draft (-46 to +0), and +4 for the final (-12 to +25). Taro's first and second attempts differ by 50 points (+8 to +83) in the first draft, with nothing changed between them, so 24 attempts show only large differences.

| By attempt | First | Second |
| --- | --- | --- |
| Taro, first draft runs right | 11 of 12 | 5 of 12 |
| Taro, final runs right | 12 of 12 | 11 of 12 |
| Python, first draft and final run right | 11 of 12 | 11 of 12 |

- **Every wrong Taro draft is a slip of syntax.** None of the 8 compiles. With only the slips corrected, all 8 pass every hidden test and `check`.
- **7 of the 8 wrong drafts ended right**, after one more version or two. The round does not show what the errors had to do with it, since no agent worked without them. The one wrong final is an agent that stopped when its first command was refused, and never ran its program.
- **The reference is most of the input.** Read whole, it is about 50,000 tokens, and 15 of 24 agents read it so. The rest is that context read again, from the cache, at each of about 9 calls.

### Mistakes

| First drafts | Mistake | Fix |
| --- | --- | --- |
| 5 of 24, do not compile | A type as Luau writes it: `{string}` or `{[string]: number}`, for `[string]` and `{[string] number}`. One also wrote the array `{0 0 0}` | All five had read the row of the reference that forbids it, so more text may not help. Take both spellings, or try a one-page guide ([#214](https://github.com/fino-run/taro/issues/214)) |
| 3 of 24, do not compile | One `)` too many at the end of a long function | The error gives the place of the extra `)`. It could also name the form that was already closed |
| 2 of 24, run right, `check` rejected them | `process.exit` in one branch | Done, [#282](https://github.com/fino-run/taro/pull/282): both pass now |
| 1 of 24, runs right, `check` rejects it | A function declared `-> (values)` that always exits: `Expected this to be '()', but got 'never'` | Compiler. #282 covers only functions without a declared result |
| 1 of 24, runs right, `check` rejects it | `(each [k: string v (pairs x)] ...)` where `x` has `unknown` keys | Docs |
| 1 of 24, runs right, `check` rejects it | The fields of an item of `(ipairs (or order.items []))`, where `order` is `any` | Docs: cast the array first |
| 1 of 24, runs right, `check` rejects it | A capture of `string.match` given to a `string` parameter | Docs, done in #282 |

The mistakes concern step 1 of the [roadmap](../../docs/roadmap.md), errors and the guide. They say nothing for or against the order of steps 2 to 4: no draft had a wrong result for a contract or a generated test to find, and no agent had a REPL.

### How it ran

- Both Python misses are `calc`, where the program exits with code 1 after a line with an error. The text gave the exit code only in general words. It now says so, and the scores above are for the old text.
- The round was scored on Linux, with the faults of the first report corrected: `tree` used names that are one directory on a Mac, and mistakes printed to standard error did not count.
- 10 Taro agents and 2 Python agents had a command refused, nearly always one that wrote a file with `>`. The prompt now says to use the tools for files.
- Nothing ran outside the agents' directories: the two commands that name `/tmp` were refused.

## Round 1, January 1, 2027

Setup A of [#269](https://github.com/fino-run/taro/issues/269): files, the whole reference, `taro` and `taro check`, on Taro d879562. 68 agents: 12 tasks from `tasks/` and 5 held-out tasks, 2 attempts each in Taro and in Python. One large Claude model, current on that day.

| | Taro, `tasks/` | Python, `tasks/` | Taro, held out | Python, held out |
| --- | --- | --- | --- | --- |
| First draft runs right | 24 of 24 (86 to 100%) | 24 of 24 (86 to 100%) | 10 of 10 (72 to 100%) | 10 of 10 (72 to 100%) |
| Final runs right | 24 of 24 | 24 of 24 | 10 of 10 | 10 of 10 |
| First draft runs right and passes `check` | 17 of 24 (51 to 85%) | | 6 of 10 (31 to 83%) | |
| Final runs right and passes `check` | 24 of 24 (86 to 100%) | | 10 of 10 (72 to 100%) | |
| Commands, median | 6.5 | 4 | 9 | 6 |

Ranges are 95% Wilson intervals. Against itself, Taro's first and second attempts at `tasks/` differ by 8 points in the `check` row (-17 to +33), and by 0 in the others.

- **This model writes correct Taro at the first try, as it does Python**, when it has the reference. These tasks cannot show a better tool making its programs more often right, because all of them already are.
- **The gap is `check`.** It rejects a third of the correct first drafts, 11 of 34. Every agent fixed it in one more version.
- **The reference costs tokens.** A Taro agent used about 43,000 more than a Python agent, and took 53 seconds on average where a Python agent took 29.

### Mistakes

None of the 11 is a bug in the program.

| First drafts | What `check` rejects | What the agent added | Fix |
| --- | --- | --- | --- |
| 8 of 34 | A file or function that ends in an `if` or `when` with `process.exit` in one branch | `nil` at the end | Compiler, [#282](https://github.com/fino-run/taro/pull/282): all 8 then pass, and 31 of the 34 first drafts |
| 3 of 34 | A capture of `string.find` or `string.gmatch` given to a `string` parameter: `Expected this to be 'string', but got 'string?'` | `(or text "")` | A row in "Writing code that passes `check`". Also in #282 |

No agent met a compile error in its program, and none used a form from another Lisp.

### What this does not show

- **Small models.** Round 2 has one.
- **An agent without the reference**, or with part of it.
- **Large programs.** These are 44 to 214 lines, in one file.

### What harder tasks need

All programs were right in both languages, so these tasks cannot rank the two, or two setups, for a large model. With #282 the `check` row has little room as well. For a large model the next set needs:

- **Work on code that is there.** Several modules with types that they share, a change or a bug to fix in them, and tests that the change must not break. An agent then has to read Taro, not only write it.
- **More than the base language.** `@taro/schema`, MCP, HTTP and tests, where Python has a library for the same job.
- **Less help.** The same tasks with a page of the reference, or none.
- **Tasks that the model sometimes fails.** Try each a few times in both languages, and keep those that either language fails now and then. Choosing by Taro's failures alone would favor Python.
- **More attempts.** About 75 for each setup to tell 80% from 95%, as #269 says.

For a small model, the tasks here are hard enough: see round 2.

### How it ran

- The `claude` command was not signed in on that machine, so subagents of one session ran the attempts from `prepare`. They have a longer system prompt and more tools than `run` gives. The prompt told them to use four.
- No transcripts were kept, so the commands outside the wrapper were not checked. The hidden tests were encrypted on that machine until the last agent had finished.
- Four programs of a pilot, and six Taro attempts whose wrapper could not find `luau-analyze`, are left out. All ten gave the right output. Of the six, three first drafts fail `check`: two in the first way above, and one on a field whose type was not declared.
- Scoring turned up three unclear rules in the tasks: how many newlines end the output, how a number written `07` is shown, and which key an error names. Programs failed on them in both languages, in the same way, 12 programs in all. Newlines at the end no longer count, and the other two cases are gone.
- The mistakes of the held-out tasks were read for the table above. For a change that it proposes, those tasks are no longer held out.
