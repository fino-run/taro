--!strict
-- JSON Schema in Taro, for `taro add mcp` and `taro add api`: `defschema` forms or types alone.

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
export type Shape = { text: string, kind: string?, optional: boolean, options: {string}, required: boolean? }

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

-- Types in Taro that stand in for schemas, made by `raw`. The key is the table itself, so that no
-- document can hold one.
local raws: {[any]: string} = setmetatable({}, { __mode = "k" }) :: any

-- A schema that is written as `text`.
local function raw(text: string): any
	local schema = {}
	raws[schema] = text
	return schema
end

export type Options = {
	-- Whether to write types alone, as for `type-alias`, and not the limits and descriptions of `defschema`.
	types: boolean?,
	-- Whether a table that allows no other fields says so.
	closed: boolean?,
	-- The names in use, and the name to try for a definition such as #/$defs/Node.
	used: {[string]: boolean}, name: (definition: string) -> string,
	-- The names of schemas by pointer, such as # for the whole one.
	names: {[string]: string}?,
	-- JSON text for a value, for the defaults named in descriptions.
	encode: ((any) -> string)?,
}
export type Definition = { name: string, text: string }
export type Converter = {
	-- The schema at a place in the document in Taro.
	visit: (schema: any) -> Shape,
	-- What `$ref` leads to, for a table that has one, and otherwise the table.
	resolve: (given: any) -> any,
	-- The schema of an object with all its fields, those of the parts of an allOf included, or nil
	-- where it is something else or a choice.
	object: (given: any) -> any,
	-- The definitions that the schemas so far refer to and that were not given before.
	definitions: () -> {Definition},
}

-- Schemas of a JSON document in Taro. A definition that a schema refers to is written once, by name.
local function converter(root: any, options: Options): Converter
	local names: {[string]: string} = options.names or {}
	local types, closed, used = options.types == true, options.closed == true, options.used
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
			or pointer:match("^#/components/schemas/([^/]+)$")
		if type(target) ~= "table" or inside[pointer] then
			return shape("any")
		elseif not defined then
			inside[pointer] = true
			local found = visit(target)
			inside[pointer] = nil
			return found
		end
		local name_ = unique(options.name(typeName(defined)), used, "")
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
			if types and kind == "number" then
				table.insert(members, shape("number"))
				continue
			end
			if kind ~= "string" and kind ~= "number" and kind ~= "boolean" then
				return shape("any")
			end
			table.insert(members, shape(if kind == "string" then keyword(value) else tostring(value)))
		end
		return union(members)
	end

	-- Adds :min and :max, from the first of the names that the schema has.
	local function limit(found: Shape, schema: any, low: string, high: string)
		if types then
			return
		end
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
		if types and (additional == true or type(additional) == "table") then
			table.insert(fields, "[string] any")
		end
		local found = shape("{" .. table.concat(fields, "\n") .. "}", "object")
		found.required = next(required) ~= nil
		if closed and additional == false then
			table.insert(found.options, ":closed true")
		end
		return found
	end

	local function resolve(given: any): any
		local at: any = given
		for _ = 1, 100 do
			local pointer: any = if type(at) == "table" then at["$ref"] else nil
			if type(pointer) ~= "string" then
				break
			end
			at = if string.sub(pointer, 1, 1) == "#" then follow(root, pointer) else nil
		end
		return at
	end

	-- One object with the fields of each part of an allOf, or nil where a part is something else.
	local function merged(schema: any, depth: number): any
		local properties: {[string]: any}, required: {string} = {}, {}
		local additional: any = schema.additionalProperties
		local parts: {any} = if type(schema.allOf) == "table" then table.clone(schema.allOf) else {}
		table.insert(parts, { properties = schema.properties, required = schema.required, type = schema.type })
		for _, given in parts do
			local part: any = resolve(given)
			if type(part) == "table" and part.allOf and depth < 20 then
				part = merged(part, depth + 1)
			end
			if type(part) ~= "table" or part.allOf or part.enum or (part.type ~= nil and part.type ~= "object")
				or ((part.anyOf or part.oneOf) and not part.properties) then
				return nil
			end
			local fields: {[string]: any} = if type(part.properties) == "table" then part.properties else {}
			for name, field in fields do
				properties[name] = field
			end
			local names_: {string} = if type(part.required) == "table" then part.required else {}
			table.move(names_, 1, #names_, #required + 1, required)
			if additional == nil then
				additional = part.additionalProperties
			end
		end
		return { type = "object", properties = properties, required = required, additionalProperties = additional }
	end

	-- The choices in the order for a type: one with a map in a place where another has an array comes
	-- first, since Luau gives an empty table there the type of the first, and `Exact` in lib/schema.taro
	-- can tell only one with the type of a map from a table with something in it.
	local function mapsFirst(choices: {any}): {any}
		-- Where a schema has arrays and where maps, by the fields that lead there.
		local function note(given: any, path: string, arrays: {[string]: boolean}, maps: {[string]: boolean}, depth: number)
			local at: any = resolve(given)
			if type(at) ~= "table" or depth > 6 then
				return
			end
			for _, parts in { at.allOf, at.anyOf, at.oneOf } :: {any} do
				for _, part in if type(parts) == "table" then parts else {} do
					note(part, path, arrays, maps, depth + 1)
				end
			end
			local kinds: {any} = if type(at.type) == "table" then at.type else { at.type }
			if table.find(kinds, "array") or at.items ~= nil then
				arrays[path] = true
				note(at.items, path .. "/*", arrays, maps, depth + 1)
			end
			local fields: {[string]: any} = if type(at.properties) == "table" then at.properties else {}
			if table.find(kinds, "object") and next(fields) == nil then
				maps[path] = true
				note(at.additionalProperties, path .. "/*", arrays, maps, depth + 1)
			end
			for name, field in fields do
				note(field, path .. "/" .. name, arrays, maps, depth + 1)
			end
		end
		local ofArrays: {{[string]: boolean}}, ofMaps: {{[string]: boolean}} = {}, {}
		for i, choice in choices do
			ofArrays[i], ofMaps[i] = {}, {}
			note(choice, "", ofArrays[i], ofMaps[i], 0)
		end
		local first: {any}, rest: {any} = {}, {}
		for i, choice in choices do
			local mixed = false
			for other, arrays in ofArrays do
				for path in arrays do
					mixed = mixed or (other ~= i and ofMaps[i][path] == true)
				end
			end
			table.insert(if mixed then first else rest, choice)
		end
		return table.move(rest, 1, #rest, #first + 1, first)
	end

	-- `field` is whether the schema is that of a field, whose description is kept.
	visit = function(schema: any, field: boolean?): Shape
		if type(schema) ~= "table" then
			return shape("any")
		end
		local found: Shape
		local kind = schema.type
		local choices = schema.anyOf or schema.oneOf
		if raws[schema] then
			found = shape(raws[schema])
		elseif schema["$ref"] ~= nil then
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
			for _, choice in if types then mapsFirst(choices) else choices do
				table.insert(members, visit(choice))
			end
			found = union(members)
		elseif type(schema.allOf) == "table" and #schema.allOf == 1 and schema.properties == nil then
			found = visit(schema.allOf[1])
		elseif type(schema.allOf) == "table" then
			local whole = merged(schema, 0)
			found = if whole then record(whole) else shape("any")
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
			found = shape(if kind == "integer" and not types then "int" else "number", kind)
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
		-- What OpenAPI 3.0 has in place of the type null.
		if schema.nullable == true and not found.optional then
			found = { text = found.text, kind = found.kind, optional = true, options = found.options, required = found.required }
		end
		if field and not types then
			local about = if type(schema.description) == "string" then oneLine(schema.description) else ""
			local default = schema.default
			if type(default) == "string" or type(default) == "number" or type(default) == "boolean" then
				about ..= (if about == "" then "" elseif about:match("%p$") then " " else ". ") .. "Default: " .. (options.encode or tostring :: any)(default)
			end
			if about ~= "" then
				found = table.clone(found)
				found.options = table.clone(found.options)
				table.insert(found.options, ":doc " .. quoted(about))
			end
		end
		return found
	end

	return {
		visit = visit,
		resolve = resolve,
		object = function(given: any): any
			local at: any = resolve(given)
			return if type(at) == "table" and not at.anyOf and not at.oneOf then merged({ allOf = { at } }, 0) else nil
		end,
		definitions = function(): {Definition}
			local found: {Definition} = {}
			local at = 1
			while pending[at] do
				table.insert(found, { name = pending[at].name, text = written(visit(pending[at].schema), false) })
				at += 1
			end
			table.clear(pending)
			return found
		end,
	}
end

return {
	converter = converter, written = written, follow = follow,
	raw = raw, quoted = quoted, keyword = keyword, oneLine = oneLine, typeName = typeName, unique = unique,
}
