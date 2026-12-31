--!strict
-- The modules that `taro add api` writes: for each tag of an OpenAPI 3 description, the types that
-- its endpoints use, and a typed function for each endpoint.
local Format = require("./format")
local JsonSchema = require("./jsonschema")
local quoted, keyword, oneLine, typeName, unique, written = JsonSchema.quoted, JsonSchema.keyword, JsonSchema.oneLine,
	JsonSchema.typeName, JsonSchema.unique, JsonSchema.written

-- `path` is the directory of the modules, and `from` the file or the address of the description.
export type Source = { path: string, from: string, description: any }
export type Module = { name: string, text: string, functions: number }
-- `server` is where the endpoint is, if that is not where the others are.
export type Endpoint = { method: string, path: string, operation: any, shared: {any}, server: string? }

local mark = "; Written by `taro add api`"
local methods = { "delete", "get", "head", "options", "patch", "post", "put", "trace" }

local function list(value: any): {any}
	return if type(value) == "table" then value else {}
end

local function map(value: any): {[string]: any}
	return if type(value) == "table" then value else {}
end

local function sortedKeys(value: any): {string}
	local keys: {string} = {}
	for key in map(value) do
		table.insert(keys, tostring(key))
	end
	table.sort(keys)
	return keys
end

local function dashed(text: string): string
	return (text:lower():gsub("[^%w]+", "-"):gsub("^%-+", ""):gsub("%-+$", ""))
end

-- The module of an endpoint without a tag: the first part of its path that says something.
local function groupOf(path: string): string
	for part in path:gmatch("[^/]+") do
		if not part:find("{", 1, true) and not part:match("^v%d[%w%.]*$") and part ~= "api" and dashed(part) ~= "" then
			return dashed(part)
		end
	end
	return "default"
end

-- The name of an endpoint's function: its operationId without the name of the module in front, or
-- its method and path, as get-users-by-id.
local function nameOf(endpoint: Endpoint, group: string): string
	local id: string = if type(endpoint.operation.operationId) == "string" then endpoint.operation.operationId else ""
	-- FastAPI adds the path and the method to the name: read_item_items__id__get.
	local added = endpoint.path:gsub("[^%w_]", "_") .. "_" .. endpoint.method
	if #id > #added and id:sub(-#added) == added then
		id = id:sub(1, -#added - 1)
	end
	local name: string
	if id:match("%w") then
		name = id
		for at = 2, #id - 1 do
			if id:sub(at, at):match("[/%._:%-]") and dashed(id:sub(1, at - 1)) == group then
				name = id:sub(at + 1)
			end
		end
	else
		name = endpoint.method
		for part in endpoint.path:gmatch("[^/]+") do
			name ..= "-" .. part:gsub("^{(.*)}$", "by-%1")
		end
	end
	name = (name:gsub("[^%w_%-]+", "-"):gsub("^%-+", ""):gsub("%-+$", ""))
	return if name:match("^[%a_]") then name else "call-" .. name
end

-- The JSON schema in the content of a body or an answer and whether there is one, and otherwise the
-- first of the types that it can have.
local function content(given: any): (any, boolean, string?)
	local types = sortedKeys(given)
	for _, wanted in { "^application/json", "^application/[%w%.%-]+%+json", "^text/json" } do
		for _, name in types do
			if name:lower():match(wanted) then
				return map(given[name]).schema, true, name
			end
		end
	end
	return nil, false, types[1]
end

type Place = { array: boolean, object: boolean }

-- Where a body has arrays, as paths such as files/*/lines, with * for any item or key, and the
-- choices between schemas of which one has an array where another has an object, by path. An empty
-- table there is sent as the schema that the rest of the value fits asks.
local function arrays(converter: JsonSchema.Converter, schema: any): ({string}, {[string]: any})
	local found: {[string]: Place}, choices: {[string]: any} = {}, {}
	local steps = 0
	local function walk(given: any, path: string, inside: {[any]: number}, depth: number, places: {[string]: Place})
		local at = converter.resolve(given)
		steps += 1
		if type(at) ~= "table" or depth > 12 or (inside[at] or 0) > 2 or steps > 20000 or choices[path] ~= nil then
			return
		end
		inside[at] = (inside[at] or 0) + 1
		for _, part in list(at.allOf) do
			walk(part, path, inside, depth + 1, places)
		end
		local options = list(at.anyOf or at.oneOf)
		if #options > 0 then
			local below: {[string]: Place} = {}
			for _, option in options do
				walk(option, path, inside, depth + 1, below)
			end
			local mixed = false
			for _, place in below do
				mixed = mixed or (place.array and place.object)
			end
			if mixed then
				choices[path] = given
			else
				for name, place in below do
					local whole = places[name] or { array = false, object = false }
					places[name] = { array = whole.array or place.array, object = whole.object or place.object }
				end
			end
		end
		local kinds: {any} = if type(at.type) == "table" then at.type else { at.type }
		local place = places[path] or { array = false, object = false }
		places[path] = place
		local below = if path == "" then "" else path .. "/"
		if table.find(kinds, "array") or at.items ~= nil then
			place.array = true
			walk(at.items, below .. "*", inside, depth + 1, places)
		end
		if table.find(kinds, "object") or at.properties ~= nil then
			place.object = true
			for _, name in sortedKeys(at.properties) do
				walk(at.properties[name], below .. name:gsub("~", "~0"):gsub("/", "~1"), inside, depth + 1, places)
			end
			if type(at.additionalProperties) == "table" then
				walk(at.additionalProperties, below .. "*", inside, depth + 1, places)
			end
		end
		inside[at] -= 1
	end
	walk(schema, "", {}, 0, found)
	local paths: {string} = {}
	for path, place in found do
		if place.array and not place.object then
			table.insert(paths, path)
		end
	end
	table.sort(paths)
	return paths, choices
end

-- Whether a schema is for the bytes of a file.
local function isFile(schema: any): boolean
	return type(schema) == "table" and schema.type == "string"
		and (schema.format == "binary" or (schema.contentMediaType ~= nil and schema.contentEncoding == nil))
end

-- A field of a form with `api.File` for each file in it, and whether it has one.
local function withFiles(converter: JsonSchema.Converter, given: any, depth: number): (any, boolean)
	local schema: any = converter.resolve(given)
	if isFile(schema) then
		return JsonSchema.raw("api.File"), true
	elseif type(schema) ~= "table" or depth > 4 then
		return given, false
	end
	local copy: any = table.clone(schema)
	local found = false
	if schema.type == "array" then
		copy.items, found = withFiles(converter, schema.items, depth + 1)
	end
	for _, key in { "anyOf", "oneOf" } do
		if type(schema[key]) == "table" then
			copy[key] = {}
			for i, choice in schema[key] do
				local has
				copy[key][i], has = withFiles(converter, choice, depth + 1)
				found = found or has
			end
		end
	end
	return if found then copy else given, found
end

local function names(found: {string}): string
	local texts: {string} = {}
	for _, name in found do
		table.insert(texts, keyword(name))
	end
	return "[" .. table.concat(texts, " ") .. "]"
end

type Named = { name: string, endpoint: Endpoint }
type Arguments = { schema: any, spec: {string}, optional: boolean, choices: {[string]: any} }

-- One table for all that an endpoint takes, as a JSON Schema, and what the request has to be told
-- about it; or why the endpoint is left out.
local function argumentsOf(converter: JsonSchema.Converter, endpoint: Endpoint): (Arguments?, string?)
	local properties: {[string]: any}, required: {string} = {}, {}
	local places: {[string]: {string}} = { query = {}, header = {} }
	local joined: {string}, deep: {string} = {}, {}
	local parameters: {any}, at: {[string]: number} = {}, {}
	for _, from in { endpoint.shared, list(endpoint.operation.parameters) } do
		for _, given in from do
			local parameter: any = converter.resolve(given)
			if type(parameter) == "table" and type(parameter.name) == "string" then
				-- An endpoint's own parameter replaces that of its path.
				local key = tostring(parameter["in"]) .. " " .. parameter.name
				at[key] = at[key] or #parameters + 1
				parameters[at[key]] = parameter
			end
		end
	end
	for _, parameter in parameters do
		local name: string, place = parameter.name, parameter["in"]
		local ignored = place == "header" and table.find({ "accept", "authorization", "content-type" }, name:lower()) ~= nil
		if (place ~= "path" and place ~= "query" and place ~= "header") or ignored then
			continue
		elseif properties[name] ~= nil then
			return nil, "two parameters named " .. name
		end
		properties[name] = if parameter.schema ~= nil then parameter.schema else { type = "string" }
		if parameter.required == true or place == "path" then
			table.insert(required, name)
		end
		if places[place] then
			table.insert(places[place], name)
		end
		if place == "query" and parameter.style == "deepObject" then
			table.insert(deep, name)
		elseif place == "query" and (parameter.explode == false or parameter.style == "pipeDelimited" or parameter.style == "spaceDelimited") then
			local mark_ = if parameter.style == "pipeDelimited" then "|" elseif parameter.style == "spaceDelimited" then " " else ","
			table.insert(joined, keyword(name) .. " " .. quoted(mark_))
		end
	end
	local spec: {string} = {}
	if #places.query > 0 then
		table.insert(spec, ":query " .. names(places.query))
	end
	if #joined > 0 then
		table.insert(spec, ":joined {" .. table.concat(joined, " ") .. "}")
	end
	if #deep > 0 then
		table.insert(spec, ":deep " .. names(deep))
	end
	if #places.header > 0 then
		table.insert(spec, ":headers " .. names(places.header))
	end

	local choices: {[string]: any} = {}
	local body: any = converter.resolve(endpoint.operation.requestBody)
	if type(body) == "table" and type(body.content) == "table" and next(body.content) ~= nil then
		local schema, isJson, kind = content(body.content)
		local form, multipart = "application/x-www-form-urlencoded", "multipart/form-data"
		local files: {string} = {}
		if not isJson and body.content[multipart] then
			-- A form with a file, or with no other way to send it.
			local parts: any = converter.object(map(body.content[multipart]).schema)
			if parts then
				parts = table.clone(parts)
				parts.properties = table.clone(parts.properties)
				local encoding = map(map(body.content[multipart]).encoding)
				for _, name in sortedKeys(parts.properties) do
					local field, has = withFiles(converter, parts.properties[name], 0)
					-- OpenAPI 3.1 can leave the schema of a file empty and give only its type.
					local wanted: any = map(encoding[name]).contentType
					if type(field) == "table" and next(field) == nil and type(wanted) == "string"
						and not string.find(wanted, "json", 1, true) and not string.find(wanted, "^text/") then
						field, has = JsonSchema.raw("api.File"), true
					end
					if has then
						parts.properties[name] = field
						table.insert(files, name)
					end
				end
			end
			if #files > 0 or not body.content[form] then
				if not parts or next(parts.properties) == nil then
					return nil, "a form without named fields"
				end
				schema, kind = parts, multipart
			end
		end
		if not isJson and kind ~= multipart and body.content[form] then
			schema, kind = map(body.content[form]).schema, form
		elseif not isJson and kind ~= multipart then
			local text = kind == nil or kind:match("^text/") or kind:match("[/+]xml") or kind:match("[/+]yaml")
			schema = if text and not isFile(converter.resolve(map(body.content[kind or ""]).schema)) then { type = "string" } else JsonSchema.raw("(| string api.File)")
		end
		local whole: any = converter.object(schema)
		local fields: {[string]: any} = {}
		for name, field in if whole then whole.properties else {} :: {[string]: any} do
			-- What only the server sets is not sent.
			if map(converter.resolve(field)).readOnly ~= true then
				fields[name] = field
			end
		end
		local flat = whole ~= nil and next(fields) ~= nil and (whole.additionalProperties == nil or whole.additionalProperties == false)
		-- A body that can be left out, but not some of its fields, is one argument.
		for _, name in if whole and body.required ~= true then whole.required else {} do
			flat = flat and fields[name] == nil
		end
		for name in fields do
			flat = flat and properties[name] == nil
		end
		if flat then
			for name, field in fields do
				properties[name] = field
			end
			for _, name in whole.required do
				if fields[name] ~= nil then
					table.insert(required, name)
				end
			end
			if body.required ~= true then
				table.insert(spec, ":optional true")
			end
		elseif properties.body ~= nil then
			return nil, "a parameter named body"
		else
			properties.body = if schema ~= nil then schema else {}
			if body.required == true then
				table.insert(required, "body")
			end
			table.insert(spec, ":whole true")
		end
		table.insert(spec, ":body " .. (if isJson then ":json" elseif kind == form then ":form" elseif kind == multipart then ":multipart"
			elseif kind and not kind:find("*", 1, true) then quoted(kind) else quoted("application/octet-stream")))
		if kind == multipart then
			if #files > 0 then
				table.insert(spec, ":files " .. names(files))
			end
			local typed: {string} = {}
			local encoding = map(map(body.content[multipart]).encoding)
			for _, name in sortedKeys(encoding) do
				local wanted: any = map(encoding[name]).contentType
				-- One of several types is the program's choice.
				if type(wanted) == "string" and not string.find(wanted, "[,*%c]") and fields[name] ~= nil then
					table.insert(typed, keyword(name) .. " " .. quoted(wanted))
				end
			end
			if #typed > 0 then
				table.insert(spec, ":types {" .. table.concat(typed, " ") .. "}")
			end
		end
		if isJson or kind == multipart then
			if isJson and (kind :: string):lower():match("^[^;%s]*") ~= "application/json" then
				table.insert(spec, ":content-type " .. quoted(kind :: string))
			end
			local paths, found = arrays(converter, schema)
			if #paths > 0 then
				table.insert(spec, ":arrays " .. names(paths))
			end
			choices = found
		end
	end
	return { schema = { type = "object", properties = properties, required = required }, spec = spec, optional = #required == 0, choices = choices }, nil
end

-- The type of what an endpoint gives: that of each answer with a status of 200 to 299.
local function resultOf(converter: JsonSchema.Converter, operation: any): string
	local answers: {any} = {}
	-- In YAML a status can be a number.
	local byStatus: {[string]: any} = {}
	for status, answer in map(operation.responses) do
		byStatus[tostring(status)] = answer
	end
	for _, status in sortedKeys(byStatus) do
		if status:match("^2%w%w$") then
			table.insert(answers, byStatus[status])
		end
	end
	if #answers == 0 and byStatus.default ~= nil then
		answers = { byStatus.default }
	end
	local texts: {string}, optional = {}, false
	for _, given in answers do
		local answer: any = converter.resolve(given)
		local schema, isJson, kind = content(map(answer).content)
		local found = if isJson then written(converter.visit(schema), false) elseif kind then "string" else "nil"
		optional = optional or found == "nil"
		if found == "any" then
			return "any"
		elseif found ~= "nil" and not table.find(texts, found) then
			table.insert(texts, found)
		end
	end
	if #texts == 0 then
		return if #answers == 0 then "any" else "nil"
	elseif #texts == 1 and not optional then
		return texts[1]
	end
	return "(| " .. table.concat(texts, " ") .. (if optional then " nil)" else ")")
end

-- The modules of a description in order of their names, and the endpoints that are left out, each
-- with the reason.
local function generate(source: Source): ({Module}, {string})
	local description = source.description
	local servers: {string} = {}
	for _, server in list(description.servers) do
		if type(server) == "table" and type(server.url) == "string" then
			table.insert(servers, oneLine(server.url))
		end
	end
	-- An address without parts to fill in, or nil.
	local function whole(server: any): string?
		local url = map(server).url
		return if type(url) == "string" then string.match(url, "^(https?://[^{}%c]*[^{}%c/])/*$") else nil
	end
	local common = whole(list(description.servers)[1])
	local groups: {[string]: {Endpoint}} = {}
	for _, path in sortedKeys(description.paths) do
		local item: any = JsonSchema.converter(description, { used = {}, name = tostring }).resolve(description.paths[path])
		for _, method in methods do
			local operation: any = map(item)[method]
			if type(operation) == "table" then
				local tag = list(operation.tags)[1]
				local group = if type(tag) == "string" and dashed(tag) ~= "" then dashed(tag) else groupOf(path)
				groups[group] = groups[group] or {}
				table.insert(groups[group], { method = method, path = path, operation = operation, shared = list(item.parameters),
					server = if common then whole(list(operation.servers)[1] or list(item.servers)[1]) else nil })
			end
		end
	end
	local info = map(description.info)
	local title = oneLine(tostring(info.title or "an API") .. " " .. tostring(info.version or ""))
	local modules: {Module}, left: {string} = {}, {}
	for _, group in sortedKeys(groups) do
		-- The type parameter of the functions is not free for a type.
		local used: {[string]: boolean}, functions: {[string]: boolean} = { A = true }, {}
		local converter = JsonSchema.converter(description, {
			types = true, used = used,
			name = function(definition: string): string
				return definition
			end,
		})
		-- Schemas with a value, for the choices in bodies.
		local schemas = JsonSchema.converter(description, {
			used = used,
			name = function(definition: string): string
				return definition .. "Schema"
			end,
		})
		local named: {Named} = {}
		for _, endpoint in groups[group] do
			table.insert(named, { name = unique(nameOf(endpoint, group), functions, "-"), endpoint = endpoint })
		end
		table.sort(named, function(a: Named, b: Named): boolean
			return a.name < b.name
		end)
		-- The names of the arguments come first, so that they do not depend on the other types.
		local typed: {string} = {}
		for i, one in named do
			typed[i] = typeName(one.name)
			while used[typed[i] .. "Args"] do
				typed[i] ..= "2"
			end
			used[typed[i] .. "Args"] = true
		end
		local code: {string}, count = {}, 0
		for i, one in named do
			local endpoint, operation = one.endpoint, one.endpoint.operation
			local where = endpoint.method:upper() .. " " .. oneLine(endpoint.path)
			local taken, reason = argumentsOf(converter, endpoint)
			if not taken then
				table.insert(left, where .. ": " .. tostring(reason))
				continue
			end
			count += 1
			table.insert(code, "\n;; " .. one.name .. "\n")
			local result = resultOf(converter, operation)
			local marks: {string} = {}
			for _, path in sortedKeys(taken.choices) do
				local name = unique(typed[i] .. "Body", used, "")
				local forms = { name .. "\n" .. written(schemas.visit(taken.choices[path]), false) }
				for _, definition in schemas.definitions() do
					table.insert(forms, definition.name .. "\n" .. definition.text)
				end
				table.insert(code, "(defschema " .. table.concat(forms, "\n") .. ")\n")
				table.insert(marks, keyword(path) .. " " .. name)
			end
			if endpoint.server and endpoint.server ~= common then
				table.insert(taken.spec, (":server {:of %s :url %s}"):format(quoted(common :: string), quoted(endpoint.server :: string)))
			end
			if #marks > 0 then
				table.insert(taken.spec, ":choices {" .. table.concat(marks, " ") .. "}")
			end
			local given = typed[i] .. "Args"
			local takes = next(taken.schema.properties) ~= nil
			if takes then
				table.insert(code, ("(export-type %s %s)\n"):format(given, written(converter.visit(taken.schema), false)))
				table.insert(code, ("(fn M.%s<A> [client: api.Client args: (| A %s%s)]"):format(one.name, given, if taken.optional then " nil" else ""))
				-- Beside the result, not around it: Luau 0.749 gives up on some large types that pass
				-- through a type function.
				table.insert(code, ("  -> (& %s (of s.Exact %s A unknown))"):format(
					result, if taken.optional then "(| " .. given .. " nil)" else given))
			else
				table.insert(code, ("(fn M.%s [client: api.Client] -> %s"):format(one.name, result))
			end
			local about: {string} = {}
			for _, text in { operation.summary or operation.description, map(operation.externalDocs).url } :: {any} do
				local line: string = if type(text) == "string" then oneLine(text) else ""
				if line ~= "" then
					table.insert(about, quoted(line):sub(2, -2))
				end
			end
			if operation.deprecated == true then
				table.insert(about, "Deprecated.")
			end
			if #about > 0 then
				table.insert(code, '  "' .. table.concat(about, "\n") .. '"')
			end
			table.insert(code, ("  (api.call client {:name %s :method %s :path %s%s} %s))"):format(
				quoted(group .. "." .. one.name), quoted(endpoint.method:upper()), quoted(endpoint.path),
				if #taken.spec > 0 then " " .. table.concat(taken.spec, " ") else "", if takes then "args" else "nil"))
		end
		if count == 0 then
			continue
		end
		local out: {string} = {
			("%s from %s. To update it, run\n; taro add api %s"):format(mark, title, oneLine(source.path)),
			"; Source: " .. oneLine(source.from),
		}
		if #servers > 0 then
			table.insert(out, "; Servers: " .. table.concat(servers, " "))
		end
		local text_ = table.concat(code)
		local withSchemas = text_:find("(defschema ", 1, true) ~= nil
		table.insert(out, (if withSchemas then "\n(import-macros {: defschema} :@taro/schema)" else "") .. "\n(local api (require :@taro/api))")
		table.insert(out, (if withSchemas or text_:find("s.Exact", 1, true) then "(local s (require :@taro/schema))\n" else "") .. "\n(local M {})")
		local definitions = converter.definitions()
		table.sort(definitions, function(a: JsonSchema.Definition, b: JsonSchema.Definition): boolean
			return a.name < b.name
		end)
		for _, definition in definitions do
			table.insert(out, ("\n(export-type %s %s)"):format(definition.name, definition.text))
		end
		table.move(code, 1, #code, #out + 1, out)
		table.insert(out, "\nM")
		local text = Format.format(table.concat(out, "\n"), source.path .. "/" .. group .. ".taro")
		table.insert(modules, { name = group .. ".taro", text = text, functions = count })
	end
	return modules, left
end

local function isGenerated(text: string): boolean
	return text:sub(1, #mark) == mark
end

-- The file or the address of the description in a generated module.
local function sourceOf(text: string): string?
	return text:match("\n; Source: ([^\n]+)")
end

return { generate = generate, isGenerated = isGenerated, sourceOf = sourceOf }
