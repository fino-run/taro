--!strict
-- What the compiler needs to go on after an error, so that it can report every error of a source, and
-- none that only follows from another.
local Reader = require("./reader")
type Node = Reader.Node
type Names = {[string]: boolean}

-- `name` is set for an unknown name.
export type Problem = { path: string, line: number, column: number, message: string, name: string? }
-- The errors found, in the file and in the macro modules it imports.
export type Recovery = { problems: {Problem} }

-- The search for errors ends after this many.
local most = 1000
-- Raised after an error was reported, to leave the form that has it.
local reported = table.freeze({})

local function token(node: Node?, value: string): boolean
	return node ~= nil and node.kind == "symbol" and node.value == value
end

local function headOf(node: Node): string
	local head = if node.kind == "list" then node.items[1] else nil
	return if head and head.kind == "symbol" then head.value else ""
end

-- Whether an error was reported in a form, so that another in the form may follow from it.
local function damaged(node: Node): boolean
	if node.hole then
		return true
	end
	for _, item in node.items do
		if damaged(item) then
			return true
		end
	end
	return false
end

-- Every name in a form, any of which a form with an error, or of a macro, may define, and whether it
-- may be a macro's. Adds to `names`.
local function namesOf(node: Node, names: Names?): Names
	local found: Names = names or {}
	for name, macro in node.hole or {} :: Names do
		found[name] = found[name] or macro
	end
	if node.kind == "symbol" then
		Reader.define(node.value, found)
	end
	for _, item in node.items do
		namesOf(item, found)
	end
	return found
end

-- Whether a form in `node` starts in column 1. Then a closing bracket is most likely missing before it,
-- and another one is too many later.
local function swallows(node: Node): boolean
	for _, item in node.items do
		if (item.kind == "list" and item.column == 1 and item.line > node.line) or swallows(item) then
			return true
		end
	end
	return false
end

-- The names that a statement with an error would bind: those in the pattern of a local or var, and that
-- of a fn.
local function namesBound(node: Node): Names
	if swallows(node) then
		return namesOf(node)
	end
	local names: Names = {}
	local op = headOf(node)
	if (op == "local" or op == "var") and node.items[2] then
		return namesOf(node.items[2])
	end
	for i = 2, if op == "fn" then #node.items else 0 do
		if node.items[i].kind == "vector" then
			break
		end
		namesOf(node.items[i], names)
	end
	return names
end

-- Where the statements of a form start. For fn, that is after the parameters and the result.
local statementsFrom: {[string]: number} = { ["do"] = 2, let = 3, when = 3, ["while"] = 3, ["for"] = 3, each = 3 }
-- Whether the items from `first` on have a part of a fn: its result, or a parameter with a type.
local function hasParameters(items: {Node}, first: number): boolean
	for i = first, #items do
		if items[i].kind == "symbol" and (items[i].value == "->" or items[i].value:match("^[^:].*:$") ~= nil) then
			return true
		end
	end
	return false
end

-- Whether a form does not look like what was meant: it calls something that is no function, such as
-- ([x: number] x) where fn is missing, or has a lone name or number among its statements. More than one
-- error in such a form is most likely one mistake. `isForm` tells whether a name is one of the
-- language's forms.
local function misshapen(node: Node, isForm: (string) -> boolean): boolean
	local items = node.items
	local head = if node.kind == "list" then items[1] else nil
	if not head then
		return false
	elseif head.kind ~= "symbol" and head.kind ~= "list" then
		return true
	elseif head.kind == "list" or not isForm(head.value) then
		if hasParameters(items, 2) then
			return true
		end
		for _, item in items do
			if headOf(item) == "local" or headOf(item) == "var" then
				-- A form with statements, such as do, is missing.
				return true
			elseif item.kind == "vector" and hasParameters(item.items, 1) then
				return true
			end
		end
		return false
	end
	local start = statementsFrom[head.value] or #items
	if head.value == "fn" then
		for i, item in items do
			if item.kind == "vector" then
				start = if token(items[i + 1], "->") then i + 3 else i + 1
				break
			end
		end
	end
	for i = start, #items - 1 do
		if items[i].kind == "symbol" or items[i].kind == "number" then
			return true
		end
	end
	return false
end

-- The errors as one text, in the order of the source, with the errors of a macro module where the first
-- of them was found. nil if `first`, which the compiler raises, is not one of them.
local function text(recovery: Recovery, first: string): string?
	local ranks: {[string]: number}, files = {}, 0
	local order: {[Problem]: number} = {}
	local problems = table.clone(recovery.problems)
	for i, problem in problems do
		order[problem] = i
		if not ranks[problem.path] then
			files += 1
			ranks[problem.path] = files
		end
	end
	table.sort(problems, function(a: Problem, b: Problem): boolean
		if a.path ~= b.path then
			return ranks[a.path] < ranks[b.path]
		elseif a.line ~= b.line then
			return a.line < b.line
		elseif a.column ~= b.column then
			return a.column < b.column
		end
		return order[a] < order[b]
	end)
	local lines: {string} = {}
	for i, problem in problems do
		lines[i] = ("%s:%d:%d: %s"):format(problem.path, problem.line, problem.column, problem.message)
	end
	return if table.find(lines, first) then table.concat(lines, "\n") else nil
end

-- The errors in a text that the compiler raised, each from its position on.
local function split(raised: string): {string}
	local errors: {string} = {}
	for _, line in raised:split("\n") do
		if #errors == 0 or line:match("^[^\n]-:%d+:%d+: ") then
			table.insert(errors, line)
		else
			errors[#errors] ..= "\n" .. line
		end
	end
	return errors
end

return {
	most = most, reported = reported, damaged = damaged, namesOf = namesOf, namesBound = namesBound,
	misshapen = misshapen, text = text, split = split,
}
