--!strict
-- The REPL for editors, `taro repl --json`: one JSON object per line in, one per line out. Each
-- operation does what the comma command of the same name does; docs/reference.md describes them.
local Repl = require("./repl")
local Recover = require("./recover")

export type Host = Repl.Host & {
	version: string,
	decodeJson: (text: string) -> any,
	-- Compiles code for the session and gives a function that runs it and gives its values as
	-- text. `file` names it in errors and is where its relative requires start.
	load: (code: string, file: string?) -> () -> {string},
	-- What code printed since the last call, on standard output and standard error.
	printed: () -> (string, string),
	-- An error's text with .taro positions.
	describe: (problem: any) -> string,
	-- Whether an error from compiling code says only that the code stops early.
	incomplete: (problem: string, file: string?) -> boolean,
}

-- A field of a reply, in the order they are written.
export type Field = { name: string, value: any }

local escapes: {[string]: string} = { ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n", ["\r"] = "\\r", ["\t"] = "\\t" }

local function encodeString(text: string): string
	if not utf8.len(text) then
		-- JSON is UTF-8. Bytes that are not become the replacement character.
		local parts: {string} = {}
		local at = 1
		while at <= #text do
			local _, bad = (utf8.len :: any)(text, at)
			table.insert(parts, text:sub(at, if bad then bad - 1 else #text))
			if not bad then
				break
			end
			table.insert(parts, "\u{FFFD}")
			at = bad + 1
		end
		text = table.concat(parts)
	end
	return '"' .. text:gsub('[%c"\\]', function(ch: string): string
		return escapes[ch] or ("\\u%04x"):format(string.byte(ch))
	end) .. '"'
end

-- JSON for an array of strings or of objects, the fields of an object, or a plain value. Written here since a
-- general encoder cannot tell an empty array from an empty object.
local encodeObject: (fields: {Field}) -> string
local function encode(field: Field): string
	local value: any = field.value
	if type(value) == "string" then
		return encodeString(value)
	elseif type(value) == "number" and value % 1 == 0 and math.abs(value) < 2 ^ 53 then
		return ("%d"):format(value)
	elseif type(value) ~= "table" then
		return tostring(value)
	elseif field.name == "error" then
		return encodeObject(value)
	end
	local parts: {string} = {}
	for _, item in value do
		table.insert(parts, if type(item) == "table" then encodeObject(item) else encodeString(item))
	end
	return "[" .. table.concat(parts, ",") .. "]"
end
function encodeObject(fields: {Field}): string
	local parts: {string} = {}
	for _, field in fields do
		table.insert(parts, encodeString(field.name) .. ":" .. encode(field))
	end
	return "{" .. table.concat(parts, ",") .. "}"
end

-- A problem such as "main.taro:3:5: unknown name x" as an object: its message, and its position
-- where it has one. An error in a .luau module has no column.
local function problemFields(text: string): {Field}
	-- An error from Lune's own functions has no position but a stack trace, whose first line
	-- with a position in loaded code is where the call is.
	local own, trace = text:match("^(.-)\nstack traceback:\n(.*)$")
	local message = own or text
	local function position(at: string): (string?, string?, string?, string?)
		local file, line, column, rest = at:match("^([^\n]-):(%d+):(%d+): (.*)$")
		if not file then
			file, line, rest = at:match("^([^\n]-%.luau?):(%d+): (.*)$")
		end
		return file, line, column, rest
	end
	local file, line, column, rest = position(message)
	if file then
		message = rest :: string
	else
		for entry in (trace or ""):gmatch("[^\n]+") do
			file, line, column = position(entry:match("^%s*(.*)$") :: string)
			if file then
				break
			end
		end
	end
	local fields: {Field} = { { name = "message", value = message } }
	if file then
		table.insert(fields, { name = "file", value = file })
		table.insert(fields, { name = "line", value = tonumber(line) })
	end
	if column then
		table.insert(fields, { name = "column", value = tonumber(column) })
	end
	return fields
end

type Operation = (Host, string, any) -> {Field}
local operations: {[string]: Operation} = {}
local order = { "eval", "doc", "find", "complete", "compile", "reload", "reset", "describe" }

-- Code from line `line` and column `column` of a file, with its positions in that file.
local function placed(code: string, request: any): string
	local function position(name: string): number
		local value = request[name]
		if value == nil then
			return 1
		elseif type(value) ~= "number" or value < 1 or value > 1e6 or value % 1 ~= 0 then
			error(name .. " must be a whole number from 1 to 1000000", 0)
		end
		return value
	end
	return string.rep("\n", position("line") - 1) .. string.rep(" ", position("column") - 1) .. code
end

local function fileOf(request: any): string?
	if request.file ~= nil and type(request.file) ~= "string" then
		error("file must be a string", 0)
	end
	return request.file
end

-- What `compile` gives for a request's code. A problem is marked as one in compiling, since only
-- that can say that the code stops early.
type CompileProblem = { taroProblem: string }
local function compiled<T>(compile: (string, string?) -> T, code: string, request: any): T
	local source, file = placed(code, request), fileOf(request)
	local done, result = pcall(compile, source, file)
	if not done then
		local problem: CompileProblem = { taroProblem = tostring(result) }
		error(problem, 0)
	end
	return result
end

function operations.eval(host: Host, code: string, request: any): {Field}
	return { { name = "values", value = compiled(host.load, code, request)() } }
end

function operations.compile(host: Host, code: string, request: any): {Field}
	return { { name = "luau", value = compiled(host.compile, code, request) } }
end

function operations.doc(host: Host, name: string): {Field}
	return { { name = "doc", value = Repl.doc(host, name) } }
end

function operations.find(host: Host, name: string): {Field}
	local place = Repl.find(host, name)
	return {
		{ name = "file", value = place.path },
		{ name = "line", value = place.line },
		{ name = "column", value = place.column },
	}
end

function operations.complete(host: Host, prefix: string): {Field}
	return { { name = "names", value = Repl.complete(host, prefix) } }
end

function operations.reload(host: Host, module: string): {Field}
	return { { name = "result", value = Repl.reload(host, module) } }
end

function operations.reset(host: Host): {Field}
	host.reset()
	return {}
end

function operations.describe(host: Host): {Field}
	return {
		{ name = "protocol", value = 1 },
		{ name = "version", value = host.version },
		{ name = "ops", value = order },
	}
end

-- Operations that take no code.
local bare: {[string]: boolean} = { reset = true, describe = true }

-- The reply to a request, without a line break.
local function reply(host: Host, line: string): string
	local fields: {Field} = {}
	local decoded, request = pcall(host.decodeJson, line)
	local id = if decoded and type(request) == "table" then request.id else nil
	if type(id) == "string" or type(id) == "number" then
		table.insert(fields, { name = "id", value = id })
	end
	local done, result = pcall(function(): {Field}
		if not decoded or type(request) ~= "table" then
			error("a request is a JSON object on one line", 0)
		end
		local operation = if type(request.op) == "string" then operations[request.op] else nil
		if not operation then
			error("op must be one of " .. table.concat(order, ", "), 0)
		end
		assert(operation)
		local code = request.code
		if not bare[request.op] and type(code) ~= "string" then
			error(request.op .. " takes a string, code", 0)
		elseif (request.op == "doc" or request.op == "find" or request.op == "reload") and not Repl.isName(code) then
			error(request.op .. " takes a name as code", 0)
		end
		return operation(host, code, request)
	end)
	if done then
		for _, field in result do
			table.insert(fields, field)
		end
	else
		local problem: any = result
		local uncompiled = type(problem) == "table" and type(problem.taroProblem) == "string"
		local incomplete = false
		-- An error value's own __tostring can fail.
		local described, text = pcall(function(): string
			return if uncompiled then problem.taroProblem else host.describe(problem)
		end)
		if uncompiled then
			-- The reply has one error, the first.
			incomplete = host.incomplete(text, request.file)
			text = Recover.split(text)[1]
		end
		local shown = problemFields(if described then text else "an error value that cannot be shown")
		if incomplete then
			table.insert(shown, { name = "incomplete", value = true })
		end
		table.insert(fields, { name = "error", value = shown })
	end
	local out, err = host.printed()
	if out ~= "" then
		table.insert(fields, { name = "out", value = out })
	end
	if err ~= "" then
		table.insert(fields, { name = "err", value = err })
	end
	return encodeObject(fields)
end

return { reply = reply, encode = encodeObject }
