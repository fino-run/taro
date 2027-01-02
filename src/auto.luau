--!strict
-- For `taro test --auto`: the parameters and results of a module's functions, as the nodes that
-- @taro/schema describes a schema with, so that it can make arguments and check results.
local Reader = require("./reader")
local Signatures = require("./signatures")
local Types = require("./types")
type Node = Reader.Node

-- A schema's description, as lib/schema.taro has it. "function" is a kind for this module alone:
-- a function that gives values of the types in `results`.
export type Shape = { kind: string, [string]: any }
export type Case = { name: string, parameters: {Shape}, rest: Shape?, results: {Shape}? }
export type Skipped = { name: string, reason: string }

export type Host = {
	-- The source of a .taro file or library that `from` requires, and its path. Raises an error for
	-- one that is not Taro.
	read: (required: string, from: string) -> (string, string),
	-- The schema that defschema made for `name` in the file `path`.
	schema: (path: string, name: string) -> any,
}

type Alias = { form: Node, generics: {string} }
type Source = { path: string, aliases: {[string]: Alias}, modules: {[string]: string}, made: {[string]: any} }

local function token(node: Node?, value: string): boolean
	return node ~= nil and node.kind == "symbol" and node.value == value
end

-- Whether a function's result is several values, or with (values) none.
local function isValues(node: Node): boolean
	return node.kind == "list" and token(node.items[1], "values")
end

local function mentions(node: Node, names: {[string]: boolean}): boolean
	for _, item in node.items do
		if mentions(item, names) then
			return true
		end
	end
	return node.kind == "symbol" and names[node.value] == true
end

local function unknown(reason: string): never
	return error({ reason = reason }, 0)
end

local function sourceOf(path: string, forms: {Node}): Source
	local source: Source = { path = path, aliases = {}, modules = {}, made = {} }
	for _, form in forms do
		local op, target, value = form.items[1], form.items[2], form.items[3]
		if form.kind ~= "list" or not op or not target or not value or target.kind ~= "symbol" then
			continue
		elseif op.value == "type-alias" or op.value == "export-type" then
			local base, list = target.value:match("^([^<>]+)<([^<>]*)>$")
			source.aliases[base or target.value] = { form = Types.plain(value), generics = if list then list:split(",") else {} }
		elseif op.value == "local" and value.kind == "list" and token(value.items[1], "require") and value.items[2] then
			local required = value.items[2]
			source.modules[target.value] = if required.kind == "string" then required.value else required.value:sub(2)
		end
	end
	return source
end

-- What to test of a module: a case for each function that it gives, and why the others have none.
local function casesOf(path: string, text: string, host: Host): ({Case}, {Skipped})
	local sources: {[string]: Source} = {}
	local forms = Reader.read(text, path)
	sources[path] = sourceOf(path, forms)

	-- `bound` has the shapes of type parameters. `given` is whether the shape is for an argument,
	-- where nothing may be left open, or for a result.
	local shapes: { of: (Node, Source, {[string]: Shape}, boolean) -> Shape } = {} :: any

	local function named(name: string, args: {Shape}, source: Source, given: boolean): Shape
		local module, field = name:match("^([^.]+)%.([^.]+)$")
		if module and field then
			local required = source.modules[module]
			if not required then
				unknown("takes " .. name)
			end
			local found, code, at = pcall(host.read, required, source.path)
			if not found then
				unknown("takes " .. name)
			end
			sources[at] = sources[at] or sourceOf(at, Reader.read(code :: string, at))
			return named(field, args, sources[at], given)
		end
		local schema = host.schema(source.path, name)
		if schema then
			return { kind = "ref", schema = schema }
		end
		local alias = source.aliases[name]
		if not alias then
			unknown((if given then "takes " else "gives ") .. name)
		end
		-- Made once, before its form is read, since a type can hold itself.
		local key = name .. (if given then " given" else "")
		-- A function is made for the call, so it cannot be behind a name.
		local function shapeOf(schema: any): Shape
			return if schema.node.kind == "function" then schema.node else { kind = "ref", schema = schema }
		end
		if #args == 0 and source.made[key] then
			source.made[key].inside = source.made[key].open
			return shapeOf(source.made[key])
		end
		local made: any = { name = name, open = true, node = { kind = "any" }, fits = function()
			return false
		end }
		if #args == 0 then
			source.made[key] = made
		end
		local bound: {[string]: Shape} = {}
		for i, generic in alias.generics do
			bound[generic] = args[i] or { kind = "any" }
		end
		made.node = shapes.of(alias.form, source, bound, given)
		made.open = false
		if made.inside and made.node.kind == "function" then
			unknown("takes a function that gives itself")
		end
		return shapeOf(made)
	end

	-- A shape inside another, where an argument has no functions.
	local function inner(form: Node, source: Source, bound: {[string]: Shape}, given: boolean): Shape
		local shape = shapes.of(form, source, bound, given)
		if given and shape.kind == "function" then
			unknown("takes a table that holds functions")
		end
		return shape
	end

	function shapes.of(form: Node, source: Source, bound: {[string]: Shape}, given: boolean): Shape
		local items = form.items
		if form.kind == "string" then
			return { kind = "literal", value = form.value }
		elseif form.kind == "symbol" then
			local name = form.value
			if name:sub(1, 1) == ":" then
				return { kind = "literal", value = name:sub(2) }
			elseif name:sub(-1) == "?" then
				local shape = table.clone(shapes.of({ kind = "symbol", value = name:sub(1, -2), items = {},
					line = form.line, column = form.column } :: any, source, bound, given))
				shape.optional = true
				return shape
			elseif bound[name] then
				return bound[name]
			elseif name == "number" then
				return if given then { kind = "number", min = -100, max = 100, nan = true } else { kind = "number", nan = true }
			elseif name == "string" or name == "boolean" or name == "nil" or name == "any" then
				return { kind = name }
			elseif name == "unknown" then
				return { kind = "any" }
			elseif name == "true" or name == "false" then
				return { kind = "literal", value = name == "true" }
			end
			return named(name, {}, source, given)
		elseif form.kind == "vector" then
			return { kind = "array", item = inner(items[1], source, bound, given) }
		elseif form.kind == "map" then
			if items[1] and items[1].kind == "vector" then
				if #items > 2 then
					unknown("takes a record that also has other keys")
				end
				return { kind = "map", key = inner(items[1].items[1], source, bound, given),
					item = inner(items[2], source, bound, given) }
			end
			local fields: {any} = {}
			for i = 1, #items, 2 do
				local name = if items[i].kind == "string" then items[i].value else items[i].value:sub(2)
				table.insert(fields, { name = name, node = inner(items[i + 1], source, bound, given) })
			end
			return { kind = "record", fields = fields }
		end
		local op = if items[1] then items[1].value else ""
		if op == "|" then
			local options: {Shape}, optional = {}, false
			for i = 2, #items do
				if token(items[i], "nil") then
					optional = true
				else
					table.insert(options, shapes.of(items[i], source, bound, given))
				end
			end
			local shape: Shape = if #options == 1 then table.clone(options[1]) else { kind = "union", options = options }
			for _, option in options do
				if #options > 1 and option.kind == "function" then
					if given then
						unknown("takes a function or another value")
					end
					-- What the function gives is not looked at.
					return { kind = "any" }
				end
			end
			shape.optional = optional or shape.optional
			return shape
		elseif op == "->" then
			local results: {Shape} = {}
			local result = items[3]
			for _, item in if isValues(result) then table.move(result.items, 2, #result.items, 1, {}) else { result } do
				-- One kind of value for `any`, since functions compare and add what a function gives.
				local shape: Shape = { kind = "integer", min = 0, max = 3 }
				table.insert(results, if token(item, "any") then shape else inner(item, source, bound, true))
			end
			return { kind = "function", results = results }
		elseif op == "of" and items[2] then
			local args: {Shape} = {}
			for i = 3, #items do
				table.insert(args, inner(items[i], source, bound, given))
			end
			return named(items[2].value, args, source, given)
		end
		return unknown("takes a type written with " .. op)
	end

	-- Calls `f`. A type that it could not read leaves no part of itself behind.
	local function whole(f: (...any) -> any, ...: any): (boolean, any)
		local ok, result = pcall(f, ...)
		if not ok then
			for _, source in sources do
				table.clear(source.made)
			end
		end
		return ok, result
	end

	local cases: {Case}, skipped: {Skipped} = {}, {}
	local signatures = Signatures.ofModule(forms)
	local names: {string} = {}
	for name in signatures do
		table.insert(names, name)
	end
	table.sort(names)
	for _, name in names do
		local signature = signatures[name]
		local ok, problem = whole(function(): ()
			-- A type parameter is a few whole numbers and NaN in arguments, so that some are
			-- equal, and anything in results.
			local arguments: {[string]: Shape}, results: {[string]: Shape} = {}, {}
			for generic in signature.generics do
				arguments[generic] = { kind = "integer", min = 0, max = 3, nan = true }
				results[generic] = { kind = "any" }
			end
			local case: Case = { name = name, parameters = {} }
			for _, parameter in signature.parameters do
				if not parameter.type then
					unknown(if parameter.rest then "takes ... with no type" else "has a parameter with no type")
				elseif parameter.rest then
					case.rest = if token(parameter.type, "any") then nil else inner(parameter.type, sources[path], arguments, true)
				elseif token(parameter.type, "any") then
					unknown("takes any, which does not say what to pass")
				else
					table.insert(case.parameters, shapes.of(parameter.type, sources[path], arguments, true))
				end
			end
			local result = signature.result
			if result then
				local all: {Shape} = {}
				for _, item in if isValues(result) then table.move(result.items, 2, #result.items, 1, {}) else { result } do
					local known, shape = whole(shapes.of, item, sources[path], results, false)
					-- A type that only the type checker can work out, such as (of Keys T), is not checked.
					-- Then nothing says what its type parameters can be either.
					if not known and mentions(item, signature.generics) then
						unknown("has types that a type function works out")
					end
					local open: Shape = { kind = "any" }
					table.insert(all, if known and (shape :: Shape).kind ~= "function" then shape :: Shape else open)
				end
				case.results = all
			end
			table.insert(cases, case)
		end)
		if not ok then
			if type(problem) ~= "table" then
				error(problem, 0)
			end
			table.insert(skipped, { name = name, reason = (problem :: any).reason })
		end
	end
	return cases, skipped
end

return { casesOf = casesOf }
