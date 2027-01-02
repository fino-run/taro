--!strict
-- Formats Taro source. Line breaks are kept as written, except before a closing bracket;
-- otherwise the formatter only changes whitespace within and at the start of lines:
--   * each line is indented by the forms open at its start;
--   * tokens on a line are separated by one space, with none just inside brackets or
--     after a quote prefix or `#`, and none added between a `]` and a keyword;
--   * closing brackets at the start of a line move to the end of the line before;
--   * runs of blank lines become one, and the file ends with one newline;
--   * a type written as in Luau, {T} or {[K]: V}, becomes [T] or {[K] V}.
-- Strings and comments are kept verbatim, apart from trailing whitespace after a comment.
local Forms = require("./forms")
local Reader = require("./reader")
local Types = require("./types")
type Node = Reader.Node

type TokenKind = "open" | "close" | "prefix" | "string" | "comment" | "atom"
-- `beside` marks a keyword right after a `]`. No space goes between the two, since {[K]:V} and
-- {[K] :V} are different types, and a macro can make a type of any forms it is given.
type Token = { kind: TokenKind, text: string, newlines: number, line: number, column: number, beside: boolean }

-- Forms whose body is indented two spaces from the opening bracket, whatever follows
-- the head on its line. Other lists, including `if` and `do`, align their items with the
-- first argument when it is on the head's line. `deftest` and `testing` are the macros of
-- the @taro/test library, and `task` the macro of @taro/task. `isBodyForm` adds heads by
-- the shape of their name.
local bodyForms: {[string]: boolean} = {}
for name in ([[fn macro local var set tset let when while for each icollect collect fcollect
	accumulate faccumulate case match case-try match-try catch doto comment type-alias export-type
	type-fn export-type-fn
	deftest testing task]]):gmatch("%S+") do
	bodyForms[name] = true
end

-- Whether a list with this head has a body. A name that starts with `def` or `with-` is
-- taken for a macro that does, as in fnlfmt, since the formatter does not expand imports.
-- A name with a `.` or `:` is a field or method, such as `defaults.get`.
local function isBodyForm(head: string): boolean
	return bodyForms[head] or head:match("^def[^.:]*$") ~= nil or head:match("^with%-[^.:]*$") ~= nil
end

local delimiter = "[%s%(%)%[%]{};\"'`,]"

-- The forms that bind names, which can have types. In the first three a value follows each name.
local binders: {[string]: boolean} = { ["local"] = true, ["var"] = true, ["let"] = true }
for name in ("fn type-fn export-type-fn for each icollect collect fcollect accumulate faccumulate"):gmatch("%S+") do
	binders[name] = false
end

-- Where the types of a file are written as in Luau: the line and column of each bracket to
-- replace, as "3:12", and of each colon to leave out. Looks only where the compiler takes a type.
-- Quoted forms and the arguments of the file's macros are data, whatever they look like, and stay.
local function luauTypes(nodes: {Node}): ({[string]: boolean}, {[string]: boolean})
	local arrays: {[string]: boolean}, colons: {[string]: boolean} = {}, {}
	-- The macros that the file defines or imports. Those of Taro's own library compile what they are given.
	local macros: {[string]: boolean} = {}
	local functions: {[string]: boolean} = { fn = true, ["type-fn"] = true, ["export-type-fn"] = true }
	-- Whether the file imports macros without naming them, so that any call may be one.
	local unnamed = false

	local function symbol(node: Node?, value: string?): boolean
		return node ~= nil and node.kind == "symbol" and (value == nil or node.value == value)
	end

	local function find(node: Node)
		local items = node.items
		local op = if node.kind == "list" and symbol(items[1]) then items[1].value else ""
		if op == "macro" and items[2] then
			macros[items[2].value] = true
		elseif op == "macros" and items[2] and items[2].kind == "map" then
			for _, key in items[2].items do
				macros[key.value:gsub("^:", "")] = true
			end
		elseif op == "macros" then
			unnamed = true
		elseif op == "import-macros" then
			for i, path in items do
				local own = (path.value:match("^:?@taro/")) ~= nil
				local binding = items[i - 1]
				if i == 2 and #items == 2 then
					unnamed = unnamed or not own
				elseif i > 2 and i % 2 == 1 and not own then
					for _, name in if binding.kind == "map" then binding.items else { binding } do
						macros[name.value:gsub("^:", "")] = true
					end
				end
			end
		end
		for _, item in items do
			find(item)
		end
	end
	for _, node in nodes do
		find(node)
	end

	local function typeAt(node: Node?)
		if not node then
			return
		end
		local array, separators = Types.luauSpelling(node)
		if array then
			arrays[node.line .. ":" .. node.column] = true
		end
		for i, item in node.items do
			if separators and separators[i] then
				colons[item.line .. ":" .. item.column] = true
			else
				typeAt(item)
			end
		end
	end

	-- The types in a pattern, and the index after the type that follows the name or pattern at `i`.
	local function pattern(items: {Node}, i: number): number
		local node = items[i]
		if symbol(node) then
			if #node.value > 1 and node.value:sub(-1) == ":" then
				typeAt(items[i + 1])
				return i + 2
			end
			return i + 1
		end
		local at = 1
		while node.items[at] do
			at = pattern(node.items, at)
		end
		if node.kind ~= "list" and symbol(items[i + 1], ":") then
			typeAt(items[i + 2])
			return i + 3
		end
		return i + 1
	end

	local function walk(node: Node)
		local items = node.items
		local head = if node.kind == "list" and symbol(items[1]) then items[1].value else nil
		local first = 1
		if head then
			if head == "quote" or head == "quasiquote" or head == "comment" or macros[head]
				or macros[head:match("^[^.]+") or head] or (unnamed and not Forms[head]) then
				return
			elseif head == "type-alias" or head == "export-type" then
				return typeAt(items[3])
			elseif head == "::" then
				typeAt(items[3])
				if items[2] then
					walk(items[2])
				end
				return
			elseif binders[head] ~= nil then
				first = if symbol(items[2], "@native") then 3 else 2
				if functions[head] and symbol(items[first]) then
					first += 1
				end
				local direct = head == "local" or head == "var"
				local bound = if direct then items elseif items[first] and items[first].kind == "vector" then items[first].items else {}
				local i = if direct then 2 else 1
				while bound[i] do
					-- After a pattern of let comes a value. In a loop, a list is the call to loop over,
					-- except for the names of several accumulators, which come first.
					if not functions[head] and not binders[head] and bound[i].kind == "list" and i > 1 then
						walk(bound[i])
						i += 1
					else
						i = pattern(bound, i)
					end
					if binders[head] and bound[i] then
						walk(bound[i])
						i += 1
					end
				end
				if direct then
					return
				end
				first += 1
				if functions[head] and symbol(items[first], "->") then
					typeAt(items[first + 1])
					first += 2
				end
			end
		end
		for i = first, #items do
			walk(items[i])
		end
	end
	for _, node in nodes do
		walk(node)
	end
	return arrays, colons
end

-- Splits source into tokens. Each token records how many newlines precede it. `first` is the line
-- of the file that source starts on.
local function tokenize(source: string, first: number): {Token}
	local tokens: {Token} = {}
	local offset = 1
	local newlines = 0
	-- The line being read, and the offset before its first character.
	local line, before = first, 0
	local function add(kind: TokenKind, text: string)
		table.insert(tokens, { kind = kind, text = text, newlines = newlines, line = line, column = offset - before,
			beside = kind == "atom" and source:sub(offset - 1, offset - 1) == "]" and text:match("^:.") ~= nil })
		newlines = 0
		for at in text:gmatch("()\n") do
			line, before = line + 1, offset + (at :: any) - 1
		end
	end
	while offset <= #source do
		local ch = source:sub(offset, offset)
		if ch == "\n" then
			newlines += 1
			line, before = line + 1, offset
			offset += 1
		elseif ch:match("%s") then
			offset += 1
		elseif ch == ";" then
			local stop = source:find("\n", offset, true) or #source + 1
			add("comment", (source:sub(offset, stop - 1):gsub("%s+$", "")))
			offset = stop
		elseif ch == "(" or ch == "[" or ch == "{" then
			add("open", ch)
			offset += 1
		elseif ch == ")" or ch == "]" or ch == "}" then
			add("close", ch)
			offset += 1
		elseif ch == "," and source:sub(offset + 1, offset + 1) == "@" then
			add("prefix", ",@")
			offset += 2
		elseif ch == "'" or ch == "`" or ch == ","
			or ch == "#" and not source:sub(offset + 1, offset + 1):match("^[%s%)%]};]?$") then
			add("prefix", ch)
			offset += 1
		elseif ch == '"' then
			local stop = offset + 1
			while stop <= #source and source:sub(stop, stop) ~= '"' do
				stop += if source:sub(stop, stop) == "\\" then 2 else 1
			end
			add("string", source:sub(offset, stop))
			offset = stop + 1
		else
			local stop = offset
			-- As in the reader, a comma inside the angle brackets of map<T,U> is part of the name.
			local angles = 0
			while stop <= #source do
				local char = source:sub(stop, stop)
				if char:match(delimiter) and not (char == "," and angles > 0) then
					break
				elseif char == "<" then
					angles += 1
				elseif char == ">" and angles > 0 then
					angles -= 1
				end
				stop += 1
			end
			add("atom", source:sub(offset, stop - 1))
			offset = stop
		end
	end
	return tokens
end

-- An open bracket: its output column, the line it is on, and what follows it there.
type Frame = {
	bracket: string, column: number, line: number, items: number,
	head: string?, argument: number?,
}

local function format(source: string, filename: string): string
	source = source:gsub("\r\n", "\n"):gsub("\r", "\n")
	-- Reject what the compiler cannot read, so formatting never changes its meaning.
	local nodes = Reader.read(source, filename)
	-- The byte order mark that the reader skips is left out.
	source = Reader.unmarked(source)
	-- A `#!` first line stays as written, above the formatted forms.
	local shebang = source:match("^#![^\n]*")
	local header, first = "", 1
	if shebang then
		header, first = shebang .. "\n", 2
		source = source:sub(#shebang + 2)
	end

	local tokens: {Token} = {}
	local arrays, colons = luauTypes(nodes)
	-- Whether each open bracket is a `{` to replace, and the newlines before a colon left out.
	local replaced: {boolean} = {}
	local kept = 0
	for _, token in tokenize(source, first) do
		local at = token.line .. ":" .. token.column
		token.newlines = math.max(token.newlines, kept)
		kept = 0
		if token.kind == "open" then
			table.insert(replaced, arrays[at] == true)
			token.text = if arrays[at] then "[" else token.text
		elseif token.kind == "close" then
			token.text = if table.remove(replaced) then "]" else token.text
		elseif colons[at] and token.text == ":" then
			kept = token.newlines
			continue
		elseif colons[at] then
			token.text, token.beside = token.text:sub(2), false
		end
		table.insert(tokens, token)
	end

	local lines: {string} = {}
	local current: {string} = {}
	local column = 0
	local stack: {Frame} = {}
	local previous: Token? = nil

	local function indent(): number
		local frame = stack[#stack]
		if not frame then
			return 0
		elseif frame.bracket ~= "(" or frame.items == 0 then
			return frame.column + 1
		elseif frame.head and isBodyForm(frame.head) then
			return frame.column + 2
		elseif frame.argument then
			return frame.argument
		elseif frame.head then
			return frame.column + 2
		end
		return frame.column + 1
	end

	local function newline(blank: boolean)
		table.insert(lines, table.concat(current))
		if blank then
			table.insert(lines, "")
		end
		current = {}
		local width = indent()
		if width > 0 then
			table.insert(current, string.rep(" ", width))
		end
		column = width
	end

	-- Count a token toward the innermost open bracket.
	local function item(token: Token, at: number)
		local frame = stack[#stack]
		if not frame then
			return
		end
		frame.items += 1
		if frame.items == 1 and #lines + 1 == frame.line and token.kind == "atom" then
			frame.head = token.text
		elseif frame.items == 2 and #lines + 1 == frame.line then
			frame.argument = at
		end
	end

	for _, token in tokens do
		local prior = previous
		if prior == nil then
			-- The first token starts the first line.
		elseif token.newlines > 0 and not (token.kind == "close" and prior.kind ~= "comment") then
			newline(token.newlines > 1)
		elseif not (prior.kind == "open" or prior.kind == "prefix" or token.kind == "close" or token.beside) then
			table.insert(current, " ")
			column += 1
		end

		local at = column
		if token.kind == "close" then
			table.remove(stack)
		elseif token.kind ~= "comment" and (prior == nil or prior.kind ~= "prefix") then
			-- A prefixed form counts once, at its prefix.
			item(token, at)
		end
		table.insert(current, token.text)
		local last = token.text:match("\n([^\n]*)$")
		column = if last then #last else column + #token.text
		if token.kind == "open" then
			table.insert(stack, { bracket = token.text, column = at, line = #lines + 1, items = 0 })
		end
		previous = token
	end
	if previous then
		table.insert(lines, table.concat(current))
	end
	while lines[#lines] == "" do
		table.remove(lines)
	end
	local formatted = header .. (if #lines == 0 then "" else table.concat(lines, "\n") .. "\n")
	-- A mark that is code must not move to the first byte, where the reader would skip it.
	return if Reader.unmarked(formatted) == formatted then formatted else " " .. formatted
end

return { format = format }
