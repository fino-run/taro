--!strict
-- The module that `taro add mcp` writes: a schema for the arguments and the result of each tool of
-- an MCP server, and a typed function for each.
local Format = require("./format")
local Reader = require("./reader")

export type Tool = { name: string, description: string?, inputSchema: any, outputSchema: any }
export type Command = { command: string, args: {string} }
export type Source = {
	path: string, command: Command, name: string, version: string, tools: {Tool},
	-- JSON text for a value, for the defaults named in descriptions.
	encode: (any) -> string,
}

local mark = "; Written by `taro add mcp`"

-- The text of a string in Taro.
local function quoted(text: string): string
	local escaped = text:gsub('[%c"\\]', function(char: string)
		return if char == "\n" then "\\n" elseif char == '"' or char == "\\" then "\\" .. char else ("\\x%02x"):format(char:byte())
	end)
	return '"' .. escaped .. '"'
end

local function plain(name: string): boolean
	return name:match("^[%a_][%w_%-]*$") ~= nil
end

-- A string as a keyword where it can be one.
local function keyword(text: string): string
	return if plain(text) then ":" .. text else quoted(text)
end

local function oneLine(text: string): string
	return (text:gsub("%s+", " "):gsub("^ ", ""):gsub(" $", ""))
end

-- ReadTextFile for read_text_file.
local function typeName(name: string): string
	local parts: {string} = {}
	for part in name:gmatch("%w+") do
		table.insert(parts, part:sub(1, 1):upper() .. part:sub(2))
	end
	local text = table.concat(parts)
	return if text:match("^%a") then text else "T" .. text
end

-- A name that is not in `used`, which gets it.
local function unique(name: string, used: {[string]: boolean}, separator: string): string
	local found, count = name, 1
	while used[found] do
		count += 1
		found = name .. separator .. count
	end
	used[found] = true
	return found
end

-- A schema in Taro. `kind` is its JSON type where it has one, and `optional` whether it allows null.
type Shape = { text: string, kind: string?, optional: boolean, options: {string}, required: boolean? }

local function shape(text: string, kind: string?): Shape
	return { text = text, kind = kind, optional = false, options = {} }
end

local function written(given: Shape, optional: boolean): string
	local text = given.text
	if (optional or given.optional) and text ~= "any" and text ~= "nil" then
		text = if text:match("^[%a][%w]*$") then text .. "?"
			elseif text:sub(1, 3) == "(| " then text:sub(1, -2) .. " nil)"
			else "(| " .. text .. " nil)"
	end
	return if #given.options > 0 then "(where " .. text .. " {" .. table.concat(given.options, " ") .. "})" else text
end

-- The largest whole number that JSON Schema libraries write where there is no limit.
local unlimited = 2 ^ 53 - 1

-- The part of a schema that a pointer such as #/properties/a names, or nil.
local function follow(root: any, pointer: string): any
	local at: any = root
	local parts = pointer:split("/")
	for i = 2, #parts do
		local key = parts[i]:gsub("%%(%x%x)", function(hex: string): string
			return string.char(tonumber(hex, 16) :: number)
		end):gsub("~1", "/"):gsub("~0", "~")
		if type(at) ~= "table" then
			return nil
		end
		-- An array index counts from 0.
		local index = tonumber(key)
		at = if at[key] ~= nil then at[key] elseif index then at[index + 1] else nil
	end
	return at
end

-- The schemas for one JSON Schema, by name: `name` first, and then those of its definitions that it
-- refers to. `closed` is whether a table that allows no other fields says so.
local function convert(root: any, name: string, closed: boolean, used: {[string]: boolean}, encode: (any) -> string): ({string}, Shape)
	local prefix = name:gsub("Args$", ""):gsub("Result$", "")
	local names: {[string]: string} = { ["#"] = name }
	-- The definitions still to write, and the pointers being written in place.
	local pending: {{name: string, schema: any}} = {}
	local inside: {[string]: boolean} = {}
	local visit: (any, boolean?) -> Shape

	local function reference(given: any): Shape
		local pointer: string = if type(given) == "string" then given else ""
		if pointer:sub(1, 1) ~= "#" then
			return shape("any")
		elseif names[pointer] then
			return shape(names[pointer])
		end
		local target = follow(root, pointer)
		local defined = pointer:match("^#/%$defs/([^/]+)$") or pointer:match("^#/definitions/([^/]+)$")
		if type(target) ~= "table" or inside[pointer] then
			return shape("any")
		elseif not defined then
			inside[pointer] = true
			local found = visit(target)
			inside[pointer] = nil
			return found
		end
		local name_ = unique(prefix .. typeName(defined), used, "")
		names[pointer] = name_
		table.insert(pending, { name = name_, schema = target })
		return shape(name_)
	end

	local function union(members: {Shape}): Shape
		local texts: {string}, seen: {[string]: boolean} = {}, {}
		local optional = false
		local only: Shape? = nil
		for _, member in members do
			optional = optional or member.optional or member.text == "nil"
			local text = written({ text = member.text, kind = member.kind, optional = false, options = member.options }, false)
			if text == "any" then
				return shape("any")
			elseif text ~= "nil" and not seen[text] then
				seen[text] = true
				only = member
				table.insert(texts, text)
			end
		end
		if #texts == 0 then
			return shape("nil")
		end
		local found = if #texts == 1 then table.clone(only :: Shape) else shape("(| " .. table.concat(texts, " ") .. ")")
		found.optional = optional
		return found
	end

	local function literals(values: {any}): Shape
		local members: {Shape} = {}
		for _, value in values do
			local kind = type(value)
			if kind ~= "string" and kind ~= "number" and kind ~= "boolean" then
				return shape("any")
			end
			table.insert(members, shape(if kind == "string" then keyword(value) else tostring(value)))
		end
		return union(members)
	end

	-- Adds :min and :max, from the first of the names that the schema has.
	local function limit(found: Shape, schema: any, low: string, high: string)
		for i, option in { ":min", ":max" } do
			local value = schema[if i == 1 then low else high]
			if type(value) == "number" and math.abs(value) < unlimited then
				table.insert(found.options, ("%s %s"):format(option, if value % 1 == 0 then ("%d"):format(value) else tostring(value)))
			end
		end
	end

	local function record(schema: any): Shape
		local properties = if type(schema.properties) == "table" then schema.properties else {}
		local additional = schema.additionalProperties
		if next(properties) == nil then
			local item = if type(additional) == "table" then written(visit(additional), false) else "any"
			return shape("{[string] " .. item .. "}", "object")
		end
		-- JSON objects come without their order: the required fields first, as the schema lists them.
		local order: {string}, required: {[string]: boolean} = {}, {}
		for _, field in if type(schema.required) == "table" then schema.required else {} do
			if properties[field] ~= nil and not required[field] then
				required[field] = true
				table.insert(order, field)
			end
		end
		local others: {string} = {}
		for field in properties do
			if not required[field] then
				table.insert(others, field)
			end
		end
		table.sort(others)
		table.move(others, 1, #others, #order + 1, order)
		local fields: {string} = {}
		for _, field in order do
			table.insert(fields, keyword(field) .. " " .. written(visit(properties[field], true), not required[field]))
		end
		local found = shape("{" .. table.concat(fields, "\n") .. "}", "object")
		found.required = next(required) ~= nil
		if closed and additional == false then
			table.insert(found.options, ":closed true")
		end
		return found
	end

	-- `field` is whether the schema is that of a field, whose description is kept.
	visit = function(schema: any, field: boolean?): Shape
		if type(schema) ~= "table" then
			return shape("any")
		end
		local found: Shape
		local kind = schema.type
		local choices = schema.anyOf or schema.oneOf
		if schema["$ref"] ~= nil then
			found = reference(schema["$ref"])
		elseif type(schema.enum) == "table" then
			found = literals(schema.enum)
			-- A null in the list is lost in decoding, and the type names it too.
			if type(kind) == "table" and table.find(kind, "null") then
				found.optional = true
			end
		elseif schema.const ~= nil then
			found = literals({ schema.const })
		elseif type(choices) == "table" and type(schema.properties) ~= "table" then
			local members: {Shape} = {}
			for _, choice in choices do
				table.insert(members, visit(choice))
			end
			found = union(members)
		elseif type(schema.allOf) == "table" and #schema.allOf == 1 and schema.properties == nil then
			found = visit(schema.allOf[1])
		elseif type(schema.allOf) == "table" then
			found = shape("any")
		elseif type(kind) == "table" then
			local members: {Shape} = {}
			for _, one in kind do
				local part = table.clone(schema)
				part.type, part.description, part.default = one, nil, nil
				table.insert(members, visit(part))
			end
			found = union(members)
		elseif kind == "string" then
			found = shape("string", kind)
			limit(found, schema, "minLength", "maxLength")
		elseif kind == "number" or kind == "integer" then
			found = shape(if kind == "integer" then "int" else "number", kind)
			limit(found, schema, "minimum", "maximum")
		elseif kind == "boolean" then
			found = shape("boolean", kind)
		elseif kind == "null" then
			found = shape("nil")
		elseif kind == "array" or (kind == nil and schema.items ~= nil) then
			local item = if type(schema.items) == "table" and #schema.items == 0 then visit(schema.items) else shape("any")
			-- A null would leave a hole in the array.
			found = shape("[" .. (if item.optional then "any" else written(item, false)) .. "]", "array")
			limit(found, schema, "minItems", "maxItems")
		elseif kind == "object" or type(schema.properties) == "table" then
			found = record(schema)
		else
			found = shape("any")
		end
		if field then
			local about = if type(schema.description) == "string" then oneLine(schema.description) else ""
			local default = schema.default
			if type(default) == "string" or type(default) == "number" or type(default) == "boolean" then
				about ..= (if about == "" then "" elseif about:match("%p$") then " " else ". ") .. "Default: " .. encode(default)
			end
			if about ~= "" then
				found = table.clone(found)
				found.options = table.clone(found.options)
				table.insert(found.options, ":doc " .. quoted(about))
			end
		end
		return found
	end

	local main = visit(root)
	local pairs_: {string} = { name .. "\n" .. written(main, false) }
	local at = 1
	while pending[at] do
		local definition = pending[at]
		table.insert(pairs_, definition.name .. "\n" .. written(visit(definition.schema), false))
		at += 1
	end
	return pairs_, main
end

-- Whether a tool takes nothing: its schema is an object that names no fields.
local function takesNothing(schema: any): boolean
	if type(schema) ~= "table" then
		return true
	end
	return (schema.properties == nil or next(schema.properties) == nil) and schema.additionalProperties ~= true
		and type(schema.additionalProperties) ~= "table" and not schema["$ref"] and not schema.anyOf and not schema.oneOf and not schema.allOf
end

local function generate(source: Source): string
	local head: {string} = {}
	local out = head
	local function add(text: string)
		table.insert(out, text)
	end
	local arguments: {string} = {}
	for _, argument in source.command.args do
		table.insert(arguments, quoted(argument))
	end
	add(("%s from %s. To update it, run\n; taro add mcp %s"):format(mark, oneLine(source.name .. " " .. source.version), oneLine(source.path)))
	add([[

(import-macros {: defschema} :@taro/schema)
(local mcp (require :@taro/mcp))
(local s (require :@taro/schema))

; The command that starts the server, which `taro add mcp` reads from here.]])
	add(("(local server: mcp.Server {:command %s :args [%s]})"):format(quoted(source.command.command), table.concat(arguments, " ")))
	add([[

(local M {})

(fn M.with-client<O,T...> [use: (-> [mcp.Client (of s.Exact mcp.Options O nil)] T...) options: (| O mcp.Options nil)]
  -> T...
  "Starts the server, gives what (use client) gives, and stops the server."
  ((:: mcp.run any) server options use))]])

	local tools = table.clone(source.tools)
	table.sort(tools, function(a: Tool, b: Tool): boolean
		return a.name < b.name
	end)
	local functions: {[string]: boolean} = { ["with-client"] = true }
	local types: {[string]: boolean} = {}
	-- The lines of each tool's comment and of its code, and the number of schemas.
	local blocks: {{ title: string, code: {string} }} = {}
	local schemaCount = 0
	for _, tool in tools do
		local base = tool.name:gsub("[^%w_%-]+", "-"):gsub("^%-+", ""):gsub("%-+$", "")
		local name = unique(if base == "" then "tool" elseif base:match("^[%a_]") then base else "tool-" .. base, functions, "-")
		-- One name for both, so that a tool's schemas stay together.
		local typed = typeName(tool.name)
		local count = 1
		while types[typed .. "Args"] or types[typed .. "Result"] do
			count += 1
			typed = typeName(tool.name) .. count
		end
		types[typed .. "Args"], types[typed .. "Result"] = true, true
		local block = { title = "\n;; " .. oneLine(tool.name) .. "\n", code = {} :: {string} }
		table.insert(blocks, block)
		out = block.code
		local given, main: Shape? = nil, nil
		if not takesNothing(tool.inputSchema) then
			given = typed .. "Args"
			local schemas, found = convert(tool.inputSchema, given :: string, true, types, source.encode)
			main = found
			schemaCount += #schemas
			add("(defschema " .. table.concat(schemas, "\n") .. ")\n")
		end
		local result = "mcp.Reply"
		if type(tool.outputSchema) == "table" then
			result = typed .. "Result"
			local schemas = convert(tool.outputSchema, result, false, types, source.encode)
			schemaCount += #schemas
			add("(defschema " .. table.concat(schemas, "\n") .. ")\n")
		end
		local optional = main ~= nil and not main.required
		if given then
			add(("(fn M.%s<A> [client: mcp.Client args: (| A %s%s)]"):format(name, given, if optional then " nil" else ""))
			add(("  -> (of s.Exact %s A %s)"):format(if optional then "(| " .. given .. " nil)" else given, result))
		else
			add(("(fn M.%s [client: mcp.Client] -> %s"):format(name, result))
		end
		local about = if type(tool.description) == "string" then (tool.description:gsub("%s+$", ""):gsub("^%s+", "")) else ""
		if about ~= "" then
			local lines = about:split("\n")
			for i, line in lines do
				lines[i] = quoted((line:gsub("%s+$", ""))):sub(2, -2)
			end
			add('  "' .. table.concat(lines, "\n") .. '"')
		end
		add(("  (mcp.call client %s %s %s %s))"):format(quoted(tool.name), if given then "args" else "nil", given or "nil",
			if result == "mcp.Reply" then "nil" else result))
	end
	out = head
	-- A schema is a local, and a Luau function has 200 at most. So where a module has many, those of
	-- each tool are in a block of their own.
	local scoped = schemaCount > 180
	for _, block in blocks do
		add(block.title)
		add((if scoped then "(do\n" else "") .. table.concat(block.code, "\n") .. (if scoped then ")" else ""))
	end
	add("\nM")
	return Format.format(table.concat(out, "\n"), source.path)
end

local function isGenerated(text: string): boolean
	return text:sub(1, #mark) == mark
end

-- The command in a generated module, or nil where it is not there as written.
local function command(text: string, path: string): Command?
	for _, form in Reader.read(text, path) do
		local value = form.items[#form.items]
		if form.kind == "list" and form.items[2] and form.items[2].value:match("^server:?$") and value.kind == "map" then
			local found: Command = { command = "", args = {} }
			for i = 1, #value.items, 2 do
				local key, item = value.items[i].value, value.items[i + 1]
				if key == ":command" and item and item.kind == "string" then
					found.command = item.value
				elseif key == ":args" and item and item.kind == "vector" then
					for _, argument in item.items do
						table.insert(found.args, argument.value)
					end
				end
			end
			return if found.command ~= "" then found else nil
		end
	end
	return nil
end

-- What differs between two generated modules, as lines to print, and how many tools are new, gone
-- and changed.
local function compare(before: string, after: string): ({string}, number, number, number)
	local function split(text: string): ({string}, {[string]: string})
		local names: {string}, blocks: {[string]: string} = {}, {}
		local name: string? = nil
		for _, line in text:split("\n") do
			local found = line:match("^;; (.*)$")
			if found then
				name = found
				table.insert(names, found)
				blocks[found] = ""
			elseif name and line ~= "" and line ~= "M" then
				blocks[name] ..= line .. "\n"
			end
		end
		return names, blocks
	end
	local oldNames, old = split(before)
	local newNames, new = split(after)
	local lines: {string} = {}
	local added, gone, changed = 0, 0, 0
	for _, name in newNames do
		if not old[name] then
			added += 1
			table.insert(lines, "new: " .. name)
		end
	end
	for _, name in oldNames do
		if not new[name] then
			gone += 1
			table.insert(lines, "gone: " .. name)
		end
	end
	-- The lines of one text that the other does not have.
	local function missing(from: string, other: string, sign: string)
		local count: {[string]: number} = {}
		for _, line in other:split("\n") do
			count[line] = (count[line] or 0) + 1
		end
		for _, line in from:split("\n") do
			if (count[line] or 0) > 0 then
				count[line] -= 1
			elseif line ~= "" then
				table.insert(lines, "  " .. sign .. " " .. line)
			end
		end
	end
	for _, name in newNames do
		if old[name] and old[name] ~= new[name] then
			changed += 1
			table.insert(lines, "changed: " .. name)
			missing(old[name], new[name], "-")
			missing(new[name], old[name], "+")
		end
	end
	return lines, added, gone, changed
end

return { generate = generate, isGenerated = isGenerated, command = command, compare = compare }
