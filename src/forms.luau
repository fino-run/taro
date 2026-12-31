--!strict
-- What the REPL's ,doc shows for each form and operator the compiler handles itself: how to
-- write it, and one or two sentences. tests/unit.luau checks that no form is missing.
-- docs/reference.md describes them in full.
export type Form = { usage: string, doc: string }

local forms: {[string]: Form} = {}
local function form(name: string, usage: string, doc: string)
	forms[name] = { usage = usage, doc = doc }
end

-- Functions and bindings
form("fn", "(fn name [param ...] -> type \"doc\" body ...)",
	"A function. The name, types and docstring are optional; ... last in the parameters takes any further arguments.")
form("hashfn", "#form, (hashfn form)",
	"A function of the arguments $1 to $9, or $..., that the form uses. $ means $1.")
form("let", "(let [name value ...] body ...)", "Binds names, in order, for the body.")
form("local", "(local name value)", "Binds an immutable name for the rest of the enclosing body.")
form("var", "(var name value), (var name: type)",
	"Binds a mutable name, which set can change. With a type and no value, declares it to be set later.")
form("set", "(set target value)", "Assigns to a var or a table field, such as (set t.field v) or (set (. t k) v).")
form("tset", "(tset table key ... value)", "Assigns to a table field: (set (. table key ...) value).")
form("values", "(values a b ...)", "Several values, in tail position or where a multiple binding takes them.")
form("pick-values", "(pick-values n expr)", "Exactly the first n values of expr, padded with nil.")

-- Control flow
form("do", "(do expr ... last)", "Evaluates in order, and gives the last value.")
form("if", "(if test yes no), (if a x b y z)", "Evaluates the branch after the first truthy test, or the last one. Without an else, nil.")
form("when", "(when test body ...)", "Runs the body when test is truthy; otherwise nil.")
form("while", "(while test body ...)", "Loops while test is truthy.")
form("for", "(for [i start stop step] body ...)", "Counts from start to stop. step is optional. &until test, last in the brackets, stops early.")
form("each", "(each [k v (pairs t)] body ...)", "Loops over an iterator or a table. &until test, last in the brackets, stops early.")
form("break", "(break)", "Leaves the loop.")
form("continue", "(continue)", "Skips to the loop's next iteration.")
form("comment", "(comment ...)", "Compiles to no code; its value is nil.")

-- Comprehensions
form("icollect", "(icollect [_ x (ipairs xs)] body)", "An array of the body's values, leaving out nil.")
form("fcollect", "(fcollect [i start stop step] body)", "An array of the body's values over a range of numbers, leaving out nil.")
form("collect", "(collect [k v (pairs t)] key value)", "A table of the keys and values the body gives.")
form("accumulate", "(accumulate [acc init k v (pairs t)] body)", "acc, after the body has replaced it on each step.")
form("faccumulate", "(faccumulate [acc init i start stop step] body)", "acc, after the body has replaced it for each number in a range.")

-- Pattern matching
form("case", "(case value pattern body ...)",
	"The body after the first pattern that matches value. (where pattern guard ...) adds conditions.")
form("match", "(match value pattern body ...)", "As case, but a name that is already a local compares against it instead of binding.")
form("case-try", "(case-try value pattern step ... (catch pattern body ...))",
	"Matches each step's value against the next pattern. The first that fails goes to the catch clauses.")
form("match-try", "(match-try value pattern step ... (catch pattern body ...))", "As case-try, with the patterns of match.")

-- Tables, methods and threading
form(".", "(. table key ...)", "Looks up each key in turn. table.key does the same for a literal key.")
form("?.", "(?. table key ...)", "As ., but nil when the table or a value along the way is nil.")
form(":", "(: value method arg ...)", "Calls a method. (value:method arg ...) does the same for a literal name.")
form("->", "(-> value step ...)", "Passes the value through each step as its first argument.")
form("->>", "(->> value step ...)", "Passes the value through each step as its last argument.")
form("-?>", "(-?> value step ...)", "As ->, but stops with nil when a step gives nil.")
form("-?>>", "(-?>> value step ...)", "As ->>, but stops with nil when a step gives nil.")
form("doto", "(doto value step ...)", "Calls each step with the value as its first argument, and gives the value.")

-- Types and native code
form("::", "(:: value type)", "A type cast.")
form("type-alias", "(type-alias Name type)", "Names a type.")
form("export-type", "(export-type Name type)", "Names a type that modules requiring this one can use.")
form("type-fn", "(type-fn Name [param ...] body ...)",
	"A function on types, which luau-analyze runs to compute a type.")
form("export-type-fn", "(export-type-fn Name [param ...] body ...)",
	"A function on types that modules requiring this one can use.")
form("native", "(native)", "First in a file: requests native code for the whole module.")

-- Macros
form("macro", "(macro name [param ...] body ...)", "Defines a macro: a function from forms to a form, run at compile time.")
form("macros", "(macros {:name (fn [param ...] body ...) ...})", "Defines several macros.")
form("import-macros", "(import-macros :./file), (import-macros {: name} :./file), (import-macros m :./file)",
	"Makes the macros of another file available: all of them, the ones named, or under a prefix.")
form("splice", "(splice form ...)",
	"Compiles its forms in its place, so that a macro can give several. Only at the top level or in a body.")
form("macrodebug", "(macrodebug form)", "The expansion of form, as a string.")
form("quote", "'form, (quote form)", "The form as data. Only in a macro.")
form("quasiquote", "`form, (quasiquote form)", "Builds a form as data, with , and ,@ inserting values. Only in a macro.")
form("unquote", ",x, (unquote x)", "In a quasiquote, inserts the value of x.")
form("unquote-splicing", ",@xs, (unquote-splicing xs)", "In a quasiquote, inserts each item of the array xs.")

-- Operators
form("+", "(+ a b ...)", "The sum.")
form("-", "(- a b ...), (- a)", "Subtracts from the first, or negates.")
form("*", "(* a b ...)", "The product.")
form("/", "(/ a b ...), (/ a)", "Divides the first, or gives 1/a.")
form("//", "(// a b ...)", "Divides, rounding down.")
form("%", "(% a b ...)", "The remainder, with the sign of the last number.")
form("^", "(^ a b)", "a to the power b.")
form("..", "(.. a b ...)", "Joins strings and numbers.")
form("=", "(= a b ...)", "Whether the values are equal. Tables compare by identity.")
form("~=", "(~= a b ...)", "Whether each value differs from the next. not= does the same.")
form("not=", "(not= a b ...)", "Whether each value differs from the next. ~= does the same.")
form("<", "(< a b ...)", "Whether each value is less than the next.")
form("<=", "(<= a b ...)", "Whether each value is at most the next.")
form(">", "(> a b ...)", "Whether each value is greater than the next.")
form(">=", "(>= a b ...)", "Whether each value is at least the next.")
form("and", "(and a b ...)", "The first falsy value, or the last value. Stops at the first falsy one.")
form("or", "(or a b ...)", "The first truthy value, or the last value. Stops at the first truthy one.")
form("not", "(not a)", "true when a is nil or false.")
form("#", "(# value)", "The length of an array or a string. length does the same.")
form("length", "(length value)", "The length of an array or a string. # does the same.")

return forms
