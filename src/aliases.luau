--!strict
-- Libraries that a project names with an alias in .luaurc, such as
-- {"aliases": {"radice": "./vendor/radice/src"}}: finding the alias, as Luau does, and laying out
-- copies of the library's modules so that they still find each other in the output of build and
-- in the files that check analyzes.
local Paths = require("./paths")

export type Host = {
	-- The directory that relative paths start from, itself from the root.
	directory: string,
	isFile: (path: string) -> boolean,
	readFile: (path: string) -> string,
	decodeJson: (text: string) -> any,
}
export type Alias = {
	name: string,
	-- The path the alias stands for, without an extension if it is a file.
	base: string,
	-- What follows the alias in the require, or "".
	rest: string,
}
-- A require between two modules, by the paths they were found at.
export type Edge = { from: string, required: string, to: string, alias: Alias? }

-- Names that Taro, Lune or Luau give a meaning.
local reserved: {[string]: boolean} = { taro = true, lune = true, self = true }

-- JSON without what .luaurc allows beyond it: // comments and commas before a closing bracket.
local function plainJson(text: string): string
	local parts: {string} = {}
	local at = 1
	while at <= #text do
		local ch = text:sub(at, at)
		if ch == '"' then
			local stop = at + 1
			while stop <= #text and text:sub(stop, stop) ~= '"' do
				stop += if text:sub(stop, stop) == "\\" then 2 else 1
			end
			table.insert(parts, text:sub(at, stop))
			at = stop + 1
		elseif text:sub(at, at + 1) == "//" then
			at = text:find("\n", at, true) or #text + 1
		elseif (ch == "}" or ch == "]") and #parts > 0 then
			-- Drop a comma that only whitespace and comments separate from the bracket.
			local last = #parts
			while last > 1 and not parts[last]:find("%S") do
				last -= 1
			end
			if parts[last] == "," then
				parts[last] = ""
			end
			table.insert(parts, ch)
			at += 1
		else
			table.insert(parts, ch)
			at += 1
		end
	end
	return table.concat(parts)
end

-- A finder of aliases, which reads each .luaurc once.
local function finder(host: Host): (from: string, required: string) -> Alias?
	-- The aliases of the .luaurc in each directory, by name in lower case: Luau ignores case.
	local configs: {[string]: {[string]: string}} = {}
	local function config(directory: string): {[string]: string}
		if configs[directory] then
			return configs[directory]
		end
		local aliases: {[string]: string} = {}
		local file = directory .. "/.luaurc"
		if host.isFile(file) then
			local read, content = pcall(function(): any
				return host.decodeJson(plainJson(host.readFile(file)))
			end)
			if not read then
				error(file .. ": " .. tostring(content):split("\n")[1], 0)
			end
			if type(content) == "table" and type(content.aliases) == "table" then
				for name, path in content.aliases do
					if type(name) == "string" and type(path) == "string" then
						aliases[name:lower()] = path
					end
				end
			end
		end
		configs[directory] = aliases
		return aliases
	end

	return function(from: string, required: string): Alias?
		local name, rest = required:match("^@([^/]+)/?(.*)$")
		if not name or not rest or reserved[name:lower()] then
			return nil
		end
		name = name:lower()
		-- "" is the root, so that a directory and "/" and a name make a path.
		local directory = Paths.absolute(Paths.parent(from), host.directory):gsub("^/$", "")
		while true do
			local path = config(directory)[name]
			if path then
				local base = Paths.absolute((path:gsub("\\", "/")), directory .. "/")
				return {
					name = name,
					-- Relative to the same place as `from`, so that a module has one path however
					-- it is required.
					base = if Paths.isAbsolute(from) then base else Paths.relative(base, host.directory),
					rest = if rest == "" then "" else Paths.normalize(rest),
				}
			end
			local above = directory:match("^(.*)/[^/]*$")
			if not above then
				return nil
			end
			directory = above
		end
	end
end

-- The path of a module as a require names it: without its extension, or "/init" and it.
local function stem(path: string): string
	local name = path:gsub("%.%w+$", "")
	return if name == "init" then "." else (name:gsub("/init$", ""))
end

-- The stem that a relative require names, from the module at `from`.
local function relativeStem(from: string, required: string): string
	local directory = Paths.parent(from)
	if required:sub(1, 6) == "@self/" then
		required = "./" .. required:sub(7)
	elseif from:match("^init%.") or from:match("/init%.[^/]*$") then
		directory = Paths.join(directory, "..")
	end
	return Paths.normalize(Paths.join(directory, required))
end

-- Where to copy the modules that aliases reach, given where the program's own modules go
-- (`placed`, from path to path in the output). Adds the copies to `placed`, under
-- .taro/aliases, and gives the path in the output that each alias stands for. Raises an error
-- where a copy could not find a module that the original does.
--
-- A library is copied with the directory that holds it, so that init modules, whose relative
-- requires start from there, keep working.
local function place(directory: string, edges: {Edge}, placed: {[string]: string}): {[string]: string}
	local function absolute(path: string): string
		return Paths.absolute(path, directory)
	end
	local copied: {[string]: boolean} = {}
	local roots: {string} = {}
	for _, edge in edges do
		if edge.alias and not placed[edge.to] then
			local root = Paths.parent(absolute(edge.alias.base))
			table.insert(roots, if root == "" then "/" else root)
		end
	end
	-- A directory inside another is copied as part of it.
	table.sort(roots)
	local groups: {{root: string, name: string}} = {}
	local names: {[string]: boolean} = {}
	for _, root in roots do
		local inside = false
		for _, group in groups do
			inside = inside or Paths.below(root, group.root) ~= nil
		end
		if not inside then
			local wanted: string = root:match("([^/:]+)$") or "root"
			local name, copy = wanted, 1
			while names[name] do
				copy += 1
				name = wanted .. "-" .. copy
			end
			names[name] = true
			table.insert(groups, { root = root, name = name })
		end
	end
	for _, edge in edges do
		if not placed[edge.to] then
			for _, group in groups do
				local path = Paths.below(absolute(edge.to), group.root)
				if path then
					copied[edge.to] = true
					placed[edge.to] = ".taro/aliases/" .. group.name .. "/" .. path:gsub("%.taro$", ".luau")
				end
			end
			if not placed[edge.to] then
				error(("%s: requires %s, which is outside the library's directory; point the alias at a directory that holds both")
					:format(edge.from, edge.required), 0)
			end
		end
	end

	local aliases: {[string]: string} = {}
	for _, edge in edges do
		local target = stem(placed[edge.to])
		local alias = edge.alias
		if alias then
			local suffix = if alias.rest == "" then "" else "/" .. alias.rest
			local whole = if target == "." then "." else "./" .. target
			local base = whole:sub(1, #whole - #suffix)
			if base == "." then
				base = "./" -- luau-analyze does not take "." for the directory itself
			end
			if whole:sub(#whole - #suffix + 1) ~= suffix or (aliases[alias.name] and aliases[alias.name] ~= base) then
				error(("%s: requires %s, but the output cannot give @%s one directory that holds all it stands for")
					:format(edge.from, edge.required, alias.name), 0)
			end
			aliases[alias.name] = base
		elseif copied[edge.from] and relativeStem(placed[edge.from], edge.required) ~= target then
			error(("%s: requires %s, which the output cannot keep in the same place relative to it")
				:format(edge.from, edge.required), 0)
		end
	end
	return aliases
end

return { finder = finder, place = place }
