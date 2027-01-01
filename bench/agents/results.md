# Results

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

- **Small models.** Only large ones could run. An earlier trial in [#214](https://github.com/fino-run/taro/issues/214) found a gap with a small one, on other tasks. Run this with `--model haiku` for that.
- **An agent without the reference**, or with part of it.
- **Large programs.** These are 44 to 214 lines, in one file.

### What harder tasks need

All programs were right in both languages, so these tasks cannot rank the two, or two setups, for a large model. With #282 the `check` row has little room as well. For a large model the next set needs:

- **Work on code that is there.** Several modules with types that they share, a change or a bug to fix in them, and tests that the change must not break. An agent then has to read Taro, not only write it.
- **More than the base language.** `@taro/schema`, MCP, HTTP and tests, where Python has a library for the same job.
- **Less help.** The same tasks with a page of the reference, or none.
- **Tasks that the model sometimes fails.** Try each a few times in both languages, and keep those that either language fails now and then. Choosing by Taro's failures alone would favor Python.
- **More attempts.** About 75 for each setup to tell 80% from 95%, as #269 says.

For a small model, the tasks here may be hard enough. Run them before writing others.

### How it ran

- The `claude` command was not signed in on that machine, so subagents of one session ran the attempts from `prepare`. They have a longer system prompt and more tools than `run` gives. The prompt told them to use four.
- No transcripts were kept, so the commands outside the wrapper were not checked. The hidden tests were encrypted on that machine until the last agent had finished.
- Four programs of a pilot, and six Taro attempts whose wrapper could not find `luau-analyze`, are left out. All ten gave the right output. Of the six, three first drafts fail `check`: two in the first way above, and one on a field whose type was not declared.
- Scoring turned up three unclear rules in the tasks: how many newlines end the output, how a number written `07` is shown, and which key an error names. Programs failed on them in both languages, in the same way, 12 programs in all. Newlines at the end no longer count, and the other two cases are gone.
- The mistakes of the held-out tasks were read for the table above. For a change that it proposes, those tasks are no longer held out.
