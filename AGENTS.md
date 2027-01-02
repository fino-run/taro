# Working on Taro

These rules apply to every change, whether a person or an agent makes it. [CONTRIBUTING.md](CONTRIBUTING.md) has the setup, the layout and the longer procedures. The issue, pull request, writing and review rules follow [fino's](https://github.com/joshrotenberg/fino/blob/main/AGENTS.md). Where the two differ, this file applies here.

## What Taro is

Taro is a general-purpose typed Lisp that compiles to strict Luau. The goal is a fast, flexible Lisp for everyday scripts and programs. It ships on Lune today, and a move to [fino](https://github.com/joshrotenberg/fino) is planned ([#215](https://github.com/fino-run/taro/issues/215)). Roblox is not a focus. Judge a proposal by whether it makes a small program shorter, clearer or more dependable.

[docs/guide.md](docs/guide.md) has the forms that most programs use, on one page, and [docs/reference.md](docs/reference.md) describes the whole language. The tests compile the examples of both. Read the guide before writing Taro, look up the rest in the reference, and do not guess syntax from Fennel, Clojure or Luau. The live roadmap is [docs/roadmap.md](docs/roadmap.md).

## The loop

| Step | From a checkout | With the `taro` executable |
| --- | --- | --- |
| Run a file | `lune run cli.luau file.taro` | `taro file.taro` |
| Try a form | `lune run cli.luau -e '(+ 1 2)'` | `taro -e '(+ 1 2)'` |
| Type-check | `lune run cli.luau check paths...` | `taro check paths...` |
| Format | `lune run cli.luau fmt paths...` | `taro fmt paths...` |
| Test | `lune run cli.luau test tests/lib` | `taro test` |
| Everything CI runs | `./scripts/test.sh` | |

## Wrong first guesses

Each row is a guess that fails, or fails confusingly, today. Remove a row when the PR that fixes its issue merges. [Coming from Fennel, Clojure or Luau](docs/reference.md#coming-from-fennel-clojure-or-luau) has more, including guesses that compile to something else without an error, such as `(:name person)` and `(each [x xs] ...)`. When code runs but fails `taro check`, see [Writing code that passes `check`](docs/reference.md#writing-code-that-passes-check).

| Guess | What happens | Write instead | Issue |
| --- | --- | --- | --- |
| A keyword in a macro is a string | It is a symbol whose name starts with `:` | Test `(and (sym? x) (= x.value ":else"))`. See "Source as forms" in [Macros](docs/reference.md#macros) | |
| `(require :@lune/fs)` first | Works, but is not needed: `fs`, `process`, `net`, `serde`, `stdio`, `regex` and `datetime` need no `require`. `task` does | `(fs.isFile path)` | |

## Issues, branches and pull requests

- Never commit to `main`. All work lands through a pull request.
- Every change has an issue. Check for an existing issue and an open pull request before starting.
- The owner claims an issue before implementation starts: create the branch, add an empty commit, push, and open a draft pull request whose body is the plan and which closes the issue.

  ```sh
  git checkout -b <type>/<short-description>
  git commit --allow-empty -m "chore(<scope>): start work on #<issue>"
  git push -u origin HEAD
  gh pr create --draft --title "<type>(<scope>): <description>" --body "<plan>. Closes #<issue>."
  ```

- A dispatched builder does not claim, push or publish. It implements in the worktree it was given and returns the result. The owner or dispatching parent holds the claim and publishes the commits.
- Keep each branch and pull request to its issue. File a new issue for anything else you find.
- Update the pull request body when the plan changes. Mark it ready when the [checks](#checks-before-every-push) pass. Ready means that it wants a [review](#review).
- Label a pull request that is waiting: `blocked`, `needs-decision` for the maintainer, or `waiting on CI`. Remove the label when the wait ends.
- Pull requests are squash merged. The pull request title becomes the commit subject on `main`, and release-please writes `CHANGELOG.md` from it. Do not edit `CHANGELOG.md` or version numbers.
- The author merges a pull request once its head commit is [approved](#review), without a separate go-ahead and, for now, without waiting for CI. A CI failure that the change causes still blocks it. A breaking change also needs the `!` marker in its title and a body that says what to use instead.
- A pull request from an outside contributor, an open API or language decision, a release pull request and everything under [Ask first](#ask-first) wait for the maintainer, approved or not.

## Commit style

Use Conventional Commits for commit subjects, pull request titles and issue titles. Always include a scope.

- Format: `type(scope): description`, lowercase, imperative, no trailing period. [Types and scopes](CONTRIBUTING.md#commit-messages)
- Branch names use the same types as `type/short-description`, without a scope, because Git does not allow a colon in a branch name.
- Mark a breaking change with `!` before the colon, so the marker survives the squash merge. A `BREAKING CHANGE:` footer may describe it but does not replace the `!`.

## Checks before every push

Run this from the repository root and push only when it passes. CI runs the same script.

```sh
./scripts/test.sh
```

- Format changed `.taro` files first, with `lune run cli.luau fmt <paths...>`.
- The script analyzes `src/` alone. When a change touches `cli.luau`, also run `luau-analyze cli.luau`, which reports only its existing `LocalShadow` warnings.
- Report the checks you ran and their results in the pull request. Say which checks you did not run, such as the editor grammar tests, which the script skips without `npm`.

## Authorship

- Commit as the configured Git user. Never change the author or committer.
- Do not add `Co-Authored-By` or any other author trailer.
- Do not add AI attribution or a generated-by footer to commits, pull requests or issues.

## Writing

These apply to commits, pull requests, issues, the README, docs and code comments.

- No em dashes.
- State facts. Describe what changed and why, and leave judgment to the reader. No marketing tone.
- Give a reproduction for every bug and every claim about behavior: the command and what it printed. Run new code with `-e` or a scratch file before it goes into a doc, an issue or a pull request, because a first guess at Taro is often wrong and only the docs are compiled by the tests.
- Do not put credentials, tokens, local paths or machine names in the repository, an issue or a pull request. The repository is public.
- Do not post a session identifier or transcript.

## Code conventions

| Rule | Why |
| --- | --- |
| For a fix, add a test that fails on `main`, and say in the pull request that it does | It shows that the test covers the bug |
| A ` ```taro ` or ` ```clojure ` block in the docs must compile; use ` ```text ` or ` ```sh ` for output, and start a `tasks.taro` example with `; tasks.taro` | `tests/docs.luau` compiles every such block, in this file too |
| Write test fixtures and test input with `\n` line endings, as bytes or with `newline="\n"` in Python | Python's text mode writes `\r\n` on Windows, where CI also runs, and `fmt --check` reports it |
| Check that a Lune API exists for the pinned version (`rokit.toml`) before designing around it | Lune 0.10 has no `chdir` and no `io` library, and `process.exec` gives a program no `:stdin` on Windows |
| Do not add a dependency without stating its license and why Lune or an existing dependency does not cover the need | Generated code depends only on Luau and the libraries that ship with Taro |

[What to change with a new form or option](CONTRIBUTING.md#changes)

## Review

- The reviewer is an independent session, not the author, and reviews every ready pull request at its exact head. [Review procedure](CONTRIBUTING.md#request-review)
- The reviewer posts one comment for each round. Its first line is the verdict, with the full commit SHA:

  ```text
  Review: approved <commit sha>
  Review: changes requested <commit sha>
  ```

- A verdict counts only when it comes from the maintainer's account and names the current head. The author never posts one on their own pull request.
- After `changes requested`, make each change or reply with the argument against it, then ask for another review. Repeat until the pull request is approved.
- An approval covers one commit. Any commit after it, a merge of `main` included, needs a new review.
- P0, P1 and P2 findings block approval. The author may decline a P3 finding with a reason on the pull request.
- After three rounds on the same point, add the `needs-decision` label and leave the pull request for the maintainer.
- Example scripts and documentation are held to correctness and clarity, not to library-grade input hardening.

## Roles

- **Maintainer.** Sets direction, approves releases and repository settings, and decides the merges that [wait for the maintainer](#issues-branches-and-pull-requests).
- **Owner.** Scopes issues, assigns work, answers review findings and merges once approved.
- **Builder.** Implements one scoped issue on its branch and returns the result to the owner. [Handoff procedure](CONTRIBUTING.md#hand-off-an-assigned-implementation-issue)
- **Reviewer.** Reviews a pinned head read-only and posts the verdict.

## Ask first

Get the maintainer's explicit approval before any of these:

- Deleting a branch you did not create, closing another person's issue, or force-pushing.
- Changing repository settings, branch protection, secrets or workflow permissions.
- Publishing a release, a tag or a package.
