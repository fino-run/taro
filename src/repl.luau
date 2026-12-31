--!strict
-- The commands of the REPL, such as ,doc and ,complete. Each gives text or raises an error; the
-- host runs code and loads modules, so this file does not depend on Lune.
local Reader = require("./reader")
local Macros = require("./macros")
local forms = require("./forms")
local taro = require("./taro")
type Node = Reader.Node

export type Place = { path: string, source: string, line: number, column: number }
export type Host = {
	state: taro.Repl,
	-- Names that need no binding, besides the session's: Luau's globals and the host's libraries.
	globals: {string},
	-- The value of an expression in the session, or an error.
	evaluate: (source: string) -> any,
	-- The Luau that a form compiles to, without the first line, leaving the session as it is.
	compile: (source: string, file: string?) -> string,
	-- The positions that line `line` of the chunk named `chunk` comes from, or none for code that
	-- did not come from a file or an entry.
	locate: (chunk: string, line: number) -> {Place},
	-- Loads a module again, by path or by its value, and says what it did. nil if no loaded
	-- module matches.
	reload: (path: string?, value: any) -> string?,
	reset: () -> (),
}

-- What ,doc and ,find know of a name.
type Definition = {
	-- How to write a call or the form, and the documentation, as lines.
	usage: string?, doc: {string},
	place: Place?,
}

-- A name, perhaps with fields, as opposed to a form.
local function isName(text: string): boolean
	return text ~= "" and not text:find("[%s%(%)%[%]{}\"';]")
end

local function isFunction(node: Node): boolean
	local head = node.items[1]
	return node.kind == "list" and head ~= nil and head.kind == "symbol"
		and (head.value == "fn" or head.value == "hashfn" or head.value == "macro")
end

-- The function form that starts at a position.
local function functionAt(source: string, line: number, column: number): Node?
	local function visit(node: Node): Node?
		if node.line == line and node.column == column and isFunction(node) then
			return node
		end
		for _, item in node.items do
			local found = visit(item)
			if found then
				return found
			end
		end
		return nil
	end
	for _, node in Reader.read(source, "") do
		local found = visit(node)
		if found then
			return found
		end
	end
	return nil
end

-- The head of a function or macro form, without its body, and its docstring.
local function describe(node: Node): (string, {string})
	local parts: {string} = {}
	local at = 1
	local count = #node.items
	if node.items[1].value == "hashfn" then
		return "#" .. Macros.view(node.items[2]), {}
	end
	while at <= count do
		local item = node.items[at]
		if not (item.kind == "symbol" and item.value == "@native") then
			table.insert(parts, Macros.view(item))
		end
		at += 1
		if item.kind == "vector" then
			break
		end
	end
	local arrow = node.items[at]
	if arrow and arrow.kind == "symbol" and arrow.value == "->" and node.items[at + 1] then
		table.insert(parts, "-> " .. Macros.view(node.items[at + 1]))
		at += 2
	end
	local text = node.items[at]
	return "(" .. table.concat(parts, " ") .. ")",
		if text and text.kind == "string" and at < count then taro.docLines(text.value) else {}
end

local function define(host: Host, name: string): Definition
	local special = forms[name]
	if special then
		return { usage = special.usage, doc = { special.doc } }
	end
	local macro = host.state.macros[name]
	if macro then
		local origin = taro.macroOrigin(macro)
		if not origin then
			return { doc = { name .. " is a macro" } }
		end
		local form = origin.form
		local place = { path = origin.path, source = origin.source, line = form.line, column = form.column }
		if isFunction(form) then
			local usage, doc = describe(form)
			if form.items[1].value == "fn" then
				usage = usage:gsub("^%(fn", function()
					return "(macro " .. name
				end)
			end
			return { usage = usage, doc = doc, place = place }
		end
		return { doc = { name .. " is a macro" }, place = place }
	end
	local value = host.evaluate(name)
	if type(value) ~= "function" then
		return { doc = { name .. " is " .. (if value == nil then "nil" else "a " .. typeof(value)) } }
	end
	local chunk, line = debug.info(value :: (...any) -> ...any, "sl")
	local places = host.locate(chunk, line)
	if #places == 0 then
		return { doc = { name .. " is a built-in function" } }
	end
	-- One of the positions is the function's, unless a macro made it or the module is Luau.
	for _, place in places do
		local readable, form = pcall(functionAt, place.source, place.line, place.column)
		if readable and form then
			local usage, doc = describe(form)
			return { usage = usage, doc = doc, place = place }
		end
	end
	return { doc = { name .. " is a function" }, place = places[1] }
end

local function doc(host: Host, name: string): string
	local definition = define(host, name)
	local lines: {string} = {}
	if definition.usage then
		table.insert(lines, definition.usage)
	end
	for _, line in definition.doc do
		table.insert(lines, if line == "" or not definition.usage then line else "  " .. line)
	end
	return table.concat(lines, "\n")
end

-- Where a function or macro was defined, or an error.
local function find(host: Host, name: string): Place
	local place = define(host, name).place
	if forms[name] then
		error(name .. " is a form of the language; ,doc " .. name .. " describes it", 0)
	elseif not place then
		error("no definition found for " .. name, 0)
	end
	return place :: Place
end

-- Loads a module again, by its path or the name it is bound to, and says what that did.
local function reload(host: Host, module: string): string
	local path = module:match("^:?(%.%.?/.*)$") or module:match("^:?(@.*)$")
	local reloaded = host.reload(path, if path then nil else host.evaluate(module))
	if not reloaded then
		error(module .. " is not a loaded module", 0)
	end
	return reloaded :: string
end

-- The names that start with `prefix`, sorted: names in scope, or for a prefix such as t.na or
-- s:up, the fields or methods of the value before the last separator.
local function complete(host: Host, prefix: string): {string}
	local found: {[string]: boolean} = {}
	local function offer(name: string)
		if name:sub(1, #prefix) == prefix then
			found[name] = true
		end
	end
	for name in host.state.macros do
		offer(name)
	end
	local base, separator = prefix:match("^(.*[^.:])([.:])[^.:]*$")
	if base and separator and isName(base) then
		local evaluated, value: any = pcall(host.evaluate, base)
		if evaluated and type(value) == "string" and separator == ":" then
			value = string
		end
		-- The value's own fields, then those of the tables its metatable falls back to.
		local seen: {[any]: boolean}, keys: {[string]: boolean} = {}, {}
		while evaluated and type(value) == "table" and not seen[value] do
			seen[value] = true
			for key, item in next, value do
				if type(key) == "string" and not keys[key] and key:match("^[A-Za-z_][A-Za-z_0-9%-?!]*$") then
					keys[key] = true
					if separator == "." or type(item) == "function" then
						offer(base .. separator .. key)
					end
				end
			end
			local meta = (getmetatable :: (any) -> any)(value)
			value = if type(meta) == "table" then rawget(meta, "__index") else nil
		end
	else
		for name in host.state.bindings do
			offer(name)
		end
		for name in forms do
			offer(name)
		end
		for _, name in host.globals do
			offer(name)
		end
	end
	local names: {string} = {}
	for name in found do
		table.insert(names, name)
	end
	table.sort(names)
	return names
end

type Command = { argument: string?, doc: string, run: (Host, string) -> string? }
local commands: {[string]: Command} = {}
local order = { "doc", "find", "complete", "compile", "reload", "reset", "help" }

commands.doc = { argument = "name", doc = "Show how to use a form, macro or function, and its docstring", run = doc }
commands.find = {
	argument = "name",
	doc = "Show where a function or macro was defined",
	run = function(host: Host, name: string): string
		local place = find(host, name)
		local text = place.source:split("\n")[place.line] or ""
		return ("%s:%d:%d: %s"):format(place.path, place.line, place.column, (text:gsub("^%s+", ""):gsub("%s+$", "")))
	end,
}
commands.complete = {
	argument = "prefix",
	doc = "List the names that start with prefix, such as ma or table.",
	run = function(host: Host, prefix: string): string?
		local names = complete(host, prefix)
		return if #names > 0 then table.concat(names, " ") else nil
	end,
}
commands.compile = {
	argument = "form",
	doc = "Show the Luau that a form compiles to, without running it",
	run = function(host: Host, source: string): string
		return host.compile(source)
	end,
}
commands.reload = {
	argument = "module",
	doc = "Load a module again, by its path, such as ./calc, or the name it is bound to",
	run = reload,
}
commands.reset = {
	doc = "Forget the session's names, macros and loaded modules",
	run = function(host: Host, _: string): string?
		host.reset()
		return nil
	end,
}
commands.help = {
	doc = "List these commands",
	run = function(_: Host, _: string): string
		local lines: {string} = {}
		for _, name in order do
			local command = commands[name]
			local usage = "," .. name .. (if command.argument then " " .. command.argument else "")
			table.insert(lines, usage .. string.rep(" ", 18 - #usage) .. command.doc)
		end
		return table.concat(lines, "\n")
	end,
}

-- The command that input starts with, or nil when it is code. An unquote has no meaning at the
-- top level, so no code starts with a comma.
local function parse(input: string): string?
	return input:match("^%s*,([%a%-]*)")
end

-- Runs a command, giving the text to show, if any.
local function run(host: Host, input: string): string?
	local name = parse(input) or ""
	local command = commands[name]
	if not command then
		error("unknown command ," .. name .. "; ,help lists the commands", 0)
	end
	local _, stop = input:find("^%s*,[%a%-]*")
	local argument = input:sub((stop :: number) + 1)
	local trimmed = argument:gsub("^%s+", ""):gsub("%s+$", "")
	if command.argument == nil then
		if trimmed ~= "" then
			error("," .. name .. " takes nothing after it", 0)
		end
	elseif trimmed == "" or (name ~= "compile" and not isName(trimmed)) then
		error("," .. name .. " expects a " .. command.argument .. "; ,help lists the commands", 0)
	end
	if name == "compile" then
		-- Spaces in place of the command keep the columns of an error those of the input.
		return command.run(host, string.rep(" ", stop :: number) .. argument)
	end
	return command.run(host, trimmed)
end

return {
	parse = parse, run = run, isName = isName,
	doc = doc, find = find, complete = complete, reload = reload,
}
