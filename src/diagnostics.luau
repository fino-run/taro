--!strict
-- What `taro check` reports, as text and as the JSON that docs/reference.md describes.
local Protocol = require("./protocol")
local Recover = require("./recover")
-- How many compile errors of a file a terminal shows.
local shown = 50

-- Text at a place in a file. `kind` is set where the text does not start with one, as that of
-- luau-analyze does: "TypeError: ...".
export type Problem = { file: string?, line: number?, column: number?, kind: string?, text: string }

-- One error from Taro's compiler, such as "src/main.taro:3:5: unknown name x", as a problem.
local function parse(text: string): Problem
	local file, line, column, rest = text:match("^([^\n]-):(%d+):(%d+): (.*)$")
	if not file then
		file, line, rest = text:match("^([^\n]-%.luau?):(%d+): (.*)$")
	end
	if not file then
		file, rest = text:match("^([^\n]-%.taro): (.*)$")
	end
	return { file = file, line = tonumber(line or ""), column = tonumber(column or ""), kind = "CompileError", text = rest or text }
end

-- The errors in a text that the compiler raised.
local function parseAll(text: string): {Problem}
	local problems: {Problem} = {}
	for _, problem in Recover.split(text) do
		table.insert(problems, parse(problem))
	end
	return problems
end

-- The text of a problem after its place, as in "src/main.taro:3:5: unknown name x".
local function show(problem: Problem): string
	local place = (if problem.file then problem.file .. ":" else "")
		.. (if problem.line then problem.line .. ":" else "")
		.. (if problem.column then problem.column .. ":" else "")
	return if place == "" then problem.text else place .. " " .. problem.text
end

-- The problems without those that say the same as one before.
local function distinct(problems: {Problem}): {Problem}
	local seen: {[string]: boolean} = {}
	local left: {Problem} = {}
	for _, problem in problems do
		local text = show(problem)
		if not seen[text] then
			seen[text] = true
			table.insert(left, problem)
		end
	end
	return left
end

-- The problems as a terminal shows them: of the compile errors of a file, the first ones, and how many
-- more there are.
local function brief(problems: {Problem}): {Problem}
	local counts: {[string]: number} = {}
	local left: {Problem} = {}
	local function close(file: string?)
		local more = (counts[file or ""] or 0) - shown
		if more > 0 then
			table.insert(left, { file = file, text = more .. (if more == 1 then " more error" else " more errors") })
		end
	end
	for i, problem in problems do
		local file = problem.file or ""
		if problem.kind == "CompileError" then
			counts[file] = (counts[file] or 0) + 1
		end
		if problem.kind ~= "CompileError" or counts[file] <= shown then
			table.insert(left, problem)
		end
		local after = problems[i + 1]
		if problem.kind == "CompileError" and not (after and after.kind == "CompileError" and after.file == problem.file) then
			close(problem.file)
		end
	end
	return left
end

-- A text that the compiler raised, as a terminal shows it. Any other text stays as it is.
local function briefText(text: string): string
	if #Recover.split(text) <= shown then
		return text
	end
	local lines: {string} = {}
	for _, problem in brief(parseAll(text)) do
		table.insert(lines, show(problem))
	end
	return table.concat(lines, "\n")
end

-- One line of JSON. `failure` says why the check did not finish.
local function encode(problems: {Problem}, unchecked: {string}, failure: string?): string
	local found: {{Protocol.Field}} = {}
	for _, problem in problems do
		local kind, message = problem.kind, problem.text
		if not kind then
			local first, rest = message:match("^(%a+): (.*)$")
			kind, message = first or "AnalyzerError", rest or message
		end
		local fields: {Protocol.Field} = {}
		local function add(name: string, value: any)
			if value ~= nil then
				table.insert(fields, { name = name, value = value })
			end
		end
		add("file", problem.file)
		add("line", problem.line)
		add("column", problem.column)
		add("severity", if (kind :: string):match("Error$") then "error" else "warning")
		add("kind", kind)
		add("message", message)
		table.insert(found, fields)
	end
	local result: {Protocol.Field} = { { name = "diagnostics", value = found }, { name = "unchecked", value = unchecked } }
	if failure then
		table.insert(result, { name = "failure", value = failure })
	end
	return Protocol.encode(result)
end

-- What `taro check --schema` prints.
local schema = [[
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "The result of taro check --json",
  "type": "object",
  "required": ["diagnostics", "unchecked"],
  "properties": {
    "diagnostics": {
      "description": "What was found. Empty if every file passed.",
      "type": "array",
      "items": {
        "type": "object",
        "required": ["severity", "kind", "message"],
        "properties": {
          "file": {
            "description": "The path, relative to the working directory if the given path is.",
            "type": "string"
          },
          "line": { "type": "integer", "minimum": 1 },
          "column": { "description": "In bytes of UTF-8.", "type": "integer", "minimum": 1 },
          "severity": { "enum": ["error", "warning"] },
          "kind": {
            "description": "CompileError, or luau-analyze's name for it, such as TypeError or LocalUnused.",
            "type": "string"
          },
          "message": { "type": "string" }
        }
      }
    },
    "unchecked": {
      "description": "The given files whose types were not checked, since they or a module they reach do not compile, or since the check did not finish.",
      "type": "array",
      "items": { "type": "string" }
    },
    "failure": { "description": "Why the check did not finish.", "type": "string" }
  }
}
]]

return {
	parse = parse, parseAll = parseAll, brief = brief, briefText = briefText, show = show, distinct = distinct, encode = encode, schema = schema,
}
