--!strict
-- Paths with forward slashes, as cli.luau and src/aliases.luau use them.

-- Resolves "." and ".." segments, keeping leading ".." of a relative path.
local function normalize(path: string): string
	local absolute = path:sub(1, 1) == "/"
	local parts: {string} = {}
	for _, part in path:split("/") do
		if part == ".." and #parts > 0 and parts[#parts] ~= ".." then
			table.remove(parts)
		elseif part == ".." and not absolute then
			table.insert(parts, part)
		elseif part ~= "." and part ~= "" and part ~= ".." then
			table.insert(parts, part)
		end
	end
	local joined = table.concat(parts, "/")
	return if absolute then "/" .. joined else (if joined == "" then "." else joined)
end

-- Paths use forward slashes, without "." segments or a trailing slash.
local function trim(path: string): string
	return normalize((path:gsub("\\", "/")))
end

local function join(directory: string, name: string): string
	return if directory == "" or directory == "." then name else directory .. "/" .. name
end

local function parent(path: string): string
	return path:match("^(.*)/[^/]*$") or "."
end

local function isAbsolute(path: string): boolean
	return path:sub(1, 1) == "/" or path:match("^%a:/") ~= nil -- a Windows drive, as in C:/
end

-- A path from the root, for one relative to `directory`, itself from the root.
local function absolute(path: string, directory: string): string
	return if isAbsolute(path) then normalize(path) else normalize(join(directory, path))
end

-- The path of `path` relative to `directory`, both from the root. A path on another Windows
-- drive has none, and is given as it is.
local function relative(path: string, directory: string): string
	local to, from = path:split("/"), (directory:gsub("/$", "")):split("/")
	if to[1] ~= from[1] then
		return path
	end
	local shared = 0
	while shared < #to and shared < #from and to[shared + 1] == from[shared + 1] do
		shared += 1
	end
	return normalize(string.rep("../", #from - shared) .. table.concat(to, "/", shared + 1))
end

-- The path of `path` below `directory`, or nil if it is not below it: "" for the directory itself.
local function below(path: string, directory: string): string?
	if path == directory then
		return ""
	end
	local prefix = if directory:sub(-1) == "/" then directory else directory .. "/"
	return if path:sub(1, #prefix) == prefix then path:sub(#prefix + 1) else nil
end

return {
	normalize = normalize, trim = trim, join = join, parent = parent,
	isAbsolute = isAbsolute, absolute = absolute, relative = relative, below = below,
}
