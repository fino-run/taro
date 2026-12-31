--!strict
-- The module that `taro add mcp` writes: a schema for the arguments and the result of each tool of
-- an MCP server, and a typed function for each.
local Format = require("./format")
local JsonSchema = require("./jsonschema")
local Reader = require("./reader")

export type Tool = { name: string, description: string?, inputSchema: any, outputSchema: any }
-- How to reach a server: the command that starts it, or its address.
export type Command = { command: string, args: {string}, url: string? }
export type Source = {
	path: string, command: Command, name: string, version: string, tools: {Tool},
	-- JSON text for a value, for the defaults named in descriptions.
	encode: (any) -> string,
}

local mark = "; Written by `taro add mcp`"

local quoted, oneLine, typeName, unique, written = JsonSchema.quoted, JsonSchema.oneLine, JsonSchema.typeName, JsonSchema.unique, JsonSchema.written

-- The schemas for one JSON Schema, by name: `name` first, and then those of its definitions that it
-- refers to. `closed` is whether a table that allows no other fields says so.
local function convert(root: any, name: string, closed: boolean, used: {[string]: boolean}, encode: (any) -> string): ({string}, JsonSchema.Shape)
	local prefix = name:gsub("Args$", ""):gsub("Result$", "")
	local converter = JsonSchema.converter(root, {
		closed = closed, used = used, names = { ["#"] = name }, encode = encode,
		name = function(definition: string): string
			return prefix .. definition
		end,
	})
	local main = converter.visit(root)
	local forms: {string} = { name .. "\n" .. written(main, false) }
	for _, definition in converter.definitions() do
		table.insert(forms, definition.name .. "\n" .. definition.text)
	end
	return forms, main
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
	local url = source.command.url
	local arguments: {string} = {}
	for _, argument in source.command.args do
		table.insert(arguments, quoted(argument))
	end
	add(("%s from %s. To update it, run\n; taro add mcp %s"):format(mark, oneLine(source.name .. " " .. source.version), oneLine(source.path)))
	add([[

(import-macros {: defschema} :@taro/schema)
(local mcp (require :@taro/mcp))
(local s (require :@taro/schema))

; ]] .. (if url then "The address of the server" else "The command that starts the server") .. ", which `taro add mcp` reads from here.")
	add(if url then ("(local server: mcp.HttpServer {:url %s})"):format(quoted(url))
		else ("(local server: mcp.Server {:command %s :args [%s]})"):format(quoted(source.command.command), table.concat(arguments, " ")))
	add(([[

(local M {})

(fn M.with-client<O,T...> [use: (-> [mcp.Client (of s.Exact OPTIONS O nil)] T...) options: (| O OPTIONS nil)]
  -> T...
  "]] .. (if url then "Connects to the server, gives what (use client) gives, and ends the session."
		else "Starts the server, gives what (use client) gives, and stops the server.") .. [["
  ((:: mcp.run any) server options use))]]):gsub("OPTIONS", if url then "mcp.HttpOptions" else "mcp.Options"))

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
		local given, main: JsonSchema.Shape? = nil, nil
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
				elseif key == ":url" and item and item.kind == "string" then
					found.url = item.value
				elseif key == ":args" and item and item.kind == "vector" then
					for _, argument in item.items do
						table.insert(found.args, argument.value)
					end
				end
			end
			return if found.command ~= "" or found.url then found else nil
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
		local functions = false
		for _, line in text:split("\n") do
			-- Before the functions, the modules of `taro add api` have the types that they share.
			local found = line:match("^;; (.*)$")
			local shared = if not found and not functions then line:match("^%(export%-type (%S+)") else nil
			functions = functions or found ~= nil
			found = found or (if shared then "type " .. shared else nil)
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
