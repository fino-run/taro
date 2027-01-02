# Taro on one page

Taro is a Lisp that compiles to strict [Luau](https://luau.org). This page has the forms that most scripts use, and is enough to write one. The [reference](reference.md) has all of them: [Where the rest is](#where-the-rest-is) says what to look up there. Do not guess a form from Fennel, Clojure or Luau.

## A program

```clojure
; means.taro: the mean for each station in a file of lines such as "north 12.5".
(type-alias Station {:name string :sum number :count number})

(fn fail [message: string]
  (stdio.ewrite (.. message "\n"))
  (process.exit 1))

(fn read-stations [text: string] -> [Station]
  (local by-name: {[string] Station} {})
  (each [i line (ipairs (text:split "\n"))]
    (local (name value) (line:match "^(%a+) (%-?[%d.]+)%s*$"))
    (local number (tonumber value))
    (if (and name number)
        (do
          (local station: Station (or (. by-name name) {:name name :sum 0 :count 0}))
          (set station.sum (+ station.sum number))
          (set station.count (+ station.count 1))
          (set (. by-name name) station))
        (not= line "")
        (fail (.. "line " i ": expected a name and a number"))))
  (icollect [_ station (pairs by-name)] station))

(local [path] [...])
(when (not (and path (fs.isFile path)))
  (fail "usage: means.taro FILE"))

(local stations (read-stations (fs.readFile path)))
(table.sort stations (fn [a: Station b: Station] -> boolean (< a.name b.name)))
(each [_ s (ipairs stations)]
  (print (string.format "%-8s %.1f" s.name (/ s.sum s.count))))
```

```sh
taro means.taro data.txt   # run it with an argument
taro check means.taro      # check its types too: a program is done when this prints nothing
taro -e '(+ 1 2)'          # try a form
taro fmt means.taro        # format it, which also shows where each form ends
```

An error reads `means.taro:12:5: message`, with the line and column of the form that it is about.

## Forms

<!-- doctest: (local xs [1 2]) (local t {:name "a"}) (local s "a b") (local x 1) (var n 0) (fn f [x] x) -->
| Taro | Luau | Notes |
| --- | --- | --- |
| `(fn add [a: number b: number] -> number (+ a b))` | `local function add(a: number, b: number): number` | The last form is the result. There is no `return`: put the rest of the body in the other branch of an `if` |
| `(fn [x] (+ x 1))`, `#(+ $1 1)` | `function(` | Functions without a name. In the short one, `$1` and `$2` are the arguments |
| `(local x 1)`, `(var n 0)`, `(set n (+ n 1))` | `local x = 1`, `local n = 0`, `n = (n + 1)` | Only a `var` and the fields of a table can be `set`. Parameters and loop names cannot. A form's name, such as `length`, `values` or `match`, cannot be a name of yours |
| `(let [a 1 b (+ a 1)] (* a b))` | `local b = (a + 1)` | Names for the forms inside `let` only |
| `(if (> n 0) "more" (< n 0) "less" "zero")` | `elseif` | Any number of tests, then the else. One form for each branch: `(do a b)` holds several |
| `(when (> n 0) (print n) (set n 0))` | `if (n > 0) then` | One branch of any number of forms |
| `(each [i x (ipairs xs)] (print i x))`, `(each [k v (pairs t)] (print k v))` | `for i, x in ipairs(xs) do`, `for k, v in pairs(t) do` | Always with `ipairs` for an array, and two names, `_` for one that is not used |
| `(for [i 1 10] (print i))`, `(while (< n 9) (set n (+ n 1)))` | `for i = 1, 10 do`, `while (n < 9) do` | `(break)` and `(continue)` come last in their branch |
| `(icollect [_ x (ipairs xs)] (* x 2))` | `for _, x in ipairs(xs) do` | An array of the results, without those that are `nil` |
| `[1 2]`, `{:name "a" :size 2}`, `{}` | `{1, 2}`, `{name = "a", size = 2}`, `{}` | `[ ]` has items and `{ }` has pairs, without commas. Arrays start at 1 |
| `t.name`, `(. xs 1)`, `(. t s)` | `t.name`, `xs[1]`, `t[s]` | `:name` is the string `"name"` |
| `(set t.name "b")`, `(set (. xs 1) 5)`, `(table.insert xs 3)` | `t.name = "b"`, `xs[1] = 5`, `table.insert(xs, 3)` | `(set (. t k) nil)` removes a key |
| `(# xs)` | `# xs` | The length, with the space |
| `(s:sub 1 2)`, `(string.rep s 3)` | `s:sub(1, 2)`, `string.rep(s, 3)` | The libraries are Luau's: `string`, `table`, `math`, `os` |
| `(.. "n=" n ", " (tostring (= n 1)))` | `tostring((n == 1))` | Joins strings and numbers. Anything else needs `tostring` |
| `(and (> n 0) (not= s ""))`, `(or t.name "none")`, `(not x)` | `((n > 0) and (s ~= ""))`, `(t.name or "none")`, `(not x)` | Only `nil` and `false` count as false. `=` compares tables by identity |
| `(// 7 2)`, `(% 7 2)`, `(/ 7 2)` | `(7 // 2)`, `(7 % 2)`, `(7 / 2)` | 3, 1 and 3.5 |
| `(local (ok result) (pcall f 1))`, `(values 1 2)` | `local ok, result = pcall(f, 1)`, `return 1, 2` | Several results. `(error "message")` raises an error |
| `(case s "a" 1 (or "b" "c") 2 _ 0)` | `== "b"` | The first pattern that matches. `_` is the else. Patterns can be tables: `{:kind :circle : r}` binds `r` |

`(local [path] [...])` takes the first argument of the program, and `(# [...])` is their number. `print` writes a line to standard output, `stdio.ewrite` text to standard error, and `(process.exit 1)` ends the program. `fs.readFile`, `fs.writeFile`, `fs.isFile`, `fs.isDir`, `fs.readDir`, `stdio.readToEnd` and `serde` need no `require`.

Keep functions short. A `)` too many or too few at the end of a long one is a frequent mistake.

## Types

Annotate the parameters and results of functions, and each table that starts empty. The rest is inferred. The colon follows the name: `x: number`. As in values, `[ ]` is an array and `{ }` has pairs. Luau's `{string}` and `{[string]: number}` work too, and `taro fmt` changes them to Taro's.

<!-- doctest: (type-alias Item {:name string}) -->
| Taro type | Luau |
| --- | --- |
| `string`, `number`, `boolean`, `any` | `string`, `number`, `boolean`, `any` |
| `[string]`, `[Item]`, `[[number]]` | `{string}`, `{Item}`, `{{number}}` |
| `{[string] number}` | `{[string]: number}` |
| `{:name string :size number?}` | `{name: string, size: number?}` |
| `number?`, `(\| [number] nil)` | `number?`, `({number} \| nil)` |
| `(\| :open :closed)` | `("open" \| "closed")` |
| `(-> [number string] boolean)` | `((number, string) -> boolean)` |

Leave out the result of a function that gives nothing.

## When `check` rejects a program that runs

<!-- doctest: (local s "k=v") (local xs [2 1]) (type-alias Item {:name string}) (local data: any {}) (local (key value) (s:match "(%w+)=(%w+)")) -->
| Taro | Luau | Why |
| --- | --- | --- |
| `(local counts: {[string] number} {})` | `local counts: {[string]: number} = {}` | An empty table has no type of its own |
| `(table.sort xs (fn [a: number b: number] -> boolean (> a b)))` | `function(a: number, b: number): boolean` | `#(> $1 $2)` has arguments of unknown type there |
| `(local items: [Item] (or data.items []))` | `local items: {Item} = (data.items or {})` | What `(serde.decode :json text)` gives is `any`. Give its parts a type before a loop over them |
| `(when (and key value) (print (key:upper) value))` | `if (key and value) then` | After `(local (key value) (s:match "(%w+)=(%w+)"))`, each of the two can be `nil`. Test them, or use `(or value "")` |
| `(fn label [s: string] -> string? (case s "" nil _ (s:upper)))` | `: string?` | A function that can also give `nil` has to say so |

[More of these](reference.md#writing-code-that-passes-check), by the message.

## Where the rest is

| For | Read |
| --- | --- |
| Functions for arrays, tables, strings and sets, such as `map`, `filter`, `group-by`, `split` and `trim` | [`@taro/core`](reference.md#core) |
| Running programs, and options such as `--count 3` | [Scripts](reference.md#scripts) |
| JSON with `null`, and data to validate | [Command line](reference.md#command-line), [Schemas](reference.md#schemas) |
| `case` with tables, several values and conditions | [Pattern matching](reference.md#pattern-matching) |
| `collect`, `accumulate` and other loops that give a value | [Comprehensions](reference.md#comprehensions) |
| `[a & rest]`, `{: name}` | [Destructuring](reference.md#destructuring) |
| Several files | [Modules](reference.md#modules) |
| Generic functions and types | [Types](reference.md#types-and-native-code) |
| Tests | [Tests](reference.md#tests) |
| A guess from another language that failed | [Coming from Fennel, Clojure or Luau](reference.md#coming-from-fennel-clojure-or-luau) |
| Macros | [Macros](reference.md#macros) |
