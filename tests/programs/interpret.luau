--!nonstrict
-- A tree-walking interpreter for Taro, written from docs/reference.md and not from the compiler.
-- It says what a program should give, so that run.luau can compare the compiled code
-- with it. It runs only the forms that generate.luau writes, and stops a program after LIMIT steps.
local LIMIT = 20000

local globals = {
	table = table, math = math, string = string, ipairs = ipairs, pairs = pairs, pcall = pcall,
	tostring = tostring, select = select, error = error, type = type, next = next, print = print,
	setmetatable = setmetatable, _G = _G,
}

local function pack(...)
	return { n = select("#", ...), ... }
end

local function spread(values)
	return table.unpack(values, 1, values.n)
end

-- Runs the forms and gives the value of the last one.
local function run(forms)
	local steps, fresh = 0, 0
	-- "break" or "continue" while a loop's body is being left.
	local leaving: string? = nil
	local eval, many, several, body, bind, matches

	local function fail(message)
		error("invalid: " .. message, 0)
	end

	local function child(scope)
		return setmetatable({}, { __index = scope })
	end

	local function one(node, scope)
		return (eval(node, scope))
	end

	local function name(node)
		return if node and node.kind == "symbol" then node.value else nil
	end

	local function isList(node, head)
		return node.kind == "list" and #node.items > 0 and (head == nil or name(node.items[1]) == head)
	end

	local function symbol(text, scope)
		if text == "nil" then
			return nil
		elseif text == "true" or text == "false" then
			return text == "true"
		elseif text == "..." then
			local cell = scope["..."]
			if not cell then fail("no ...") end
			return spread(cell.value)
		elseif #text > 1 and text:sub(1, 1) == ":" then
			return text:sub(2)
		end
		if text == "$" or text:sub(1, 2) == "$." then
			text = "$1" .. text:sub(2)
		end
		local parts = text:split(".")
		local cell = scope[parts[1]]
		local value
		if cell then
			value = cell.value
		elseif globals[parts[1]] ~= nil then
			value = globals[parts[1]]
		else
			fail("unbound " .. parts[1])
		end
		for index = 2, #parts do
			value = value[parts[index]]
		end
		return value
	end

	-- The bindings in a vector as { pattern, next index }, with a type after `name:` or a lone
	-- `:` left out.
	local function typed(items, index)
		local node = items[index]
		if not node then fail("expected a binding") end
		local text = name(node)
		if text and #text > 1 and text:sub(-1) == ":" then
			local plain = table.clone(node)
			plain.value = text:sub(1, -2)
			return plain, index + 2
		elseif name(items[index + 1]) == ":" then
			return node, index + 3
		end
		return node, index + 1
	end

	local function declare(node, value, scope, mutable)
		local text = name(node)
		if not text or not text:match("^[%a_]") or text:find("[.:]") then fail("expected a name") end
		if text ~= "_" then
			scope[text] = { value = value, mutable = mutable }
		end
	end

	-- Calls visit(pattern, value) for each part of a [..] or {..} pattern.
	local function parts(pattern, value, visit)
		local items = pattern.items
		local index, position = 1, 1
		while index <= #items do
			local node = items[index]
			if name(node) == "&as" then
				return visit((typed(items, index + 1)), value)
			elseif pattern.kind == "vector" then
				if name(node) == "&" then
					local rest
					rest, index = typed(items, index + 1)
					if not visit(rest, { table.unpack(value, position) }) then return false end
				else
					node, index = typed(items, index)
					if not visit(node, value[position]) then return false end
					position += 1
				end
			else
				local key
				if name(node) == ":" then
					node, index = typed(items, index + 1)
					key = node.value
				else
					key = one(node, {})
					node, index = typed(items, index + 1)
				end
				if not visit(node, value[key]) then return false end
			end
		end
		return true
	end

	function bind(pattern, value, scope, mutable)
		if pattern.kind == "symbol" then
			declare(pattern, value, scope, mutable)
		elseif pattern.kind == "vector" or pattern.kind == "map" then
			parts(pattern, value, function(part, item)
				bind(part, item, scope, mutable)
				return true
			end)
		else
			fail("bad pattern")
		end
		return true
	end

	-- Binds a name, a pattern or the names of (a b) to the values of `node`.
	local function bindValue(pattern, node, scope, into, mutable)
		if pattern.kind == "list" then
			local values = pack(several(node, scope))
			local index, position = 1, 1
			while index <= #pattern.items do
				local part
				part, index = typed(pattern.items, index)
				bind(part, values[position], into, mutable)
				position += 1
			end
		else
			bind(pattern, one(node, scope), into, mutable)
		end
	end

	-- Whether the values match, with the names in `found`.
	function matches(pattern, value, scope, found, same)
		local text = name(pattern)
		if text then
			if text == "_" then
				return true
			elseif text:match("^:.") or text == "nil" or text == "true" or text == "false" then
				return value == symbol(text, scope)
			elseif text:sub(1, 1) == "?" then
				found[text:sub(2)] = { value = value }
				return true
			elseif rawget(found, text) then
				return rawget(found, text).value == value
			elseif same and scope[text] then
				return scope[text].value == value
			elseif value == nil then
				return false
			end
			declare(pattern, value, found)
			return true
		elseif pattern.kind == "number" or pattern.kind == "string" then
			return value == one(pattern, scope)
		elseif pattern.kind ~= "list" then
			return type(value) == "table" and parts(pattern, value, function(part, item)
				return matches(part, item, scope, found, same)
			end)
		end
		local items = pattern.items
		local head = name(items[1])
		if head == "=" then
			return value == one(items[2], scope)
		elseif head == "or" then
			for index = 2, #items do
				local trial = setmetatable({}, { __index = scope })
				for key, cell in pairs(found) do trial[key] = cell end
				if matches(items[index], value, scope, trial, same) then
					for key, cell in pairs(trial) do found[key] = cell end
					return true
				end
			end
			return false
		elseif head == "where" then
			if not matches(items[2], value, scope, found, same) then return false end
			for index = 3, #items do
				if not one(items[index], found) then return false end
			end
			return true
		end
		return fail("bad case pattern")
	end

	-- A clause's pattern against several values.
	local function matchesAll(pattern, values, scope, found, same)
		if isList(pattern) then
			local head = name(pattern.items[1])
			if head == "where" then
				if not matchesAll(pattern.items[2], values, scope, found, same) then return false end
				for index = 3, #pattern.items do
					if not one(pattern.items[index], found) then return false end
				end
				return true
			elseif head ~= "or" and head ~= "=" then
				for index, part in pattern.items do
					if not matches(part, values[index], scope, found, same) then return false end
				end
				return true
			end
		end
		return matches(pattern, values[1], scope, found, same)
	end

	-- Statements in a scope of their own, or in `scope` when `here`. `tail` passes on several
	-- values, and "must" also makes a case that nothing matches an error.
	function body(items, first, scope, tail)
		for index = first, #items - 1 do
			-- A new scope, so that functions made before a name is bound again keep the old one.
			scope = child(scope)
			eval(items[index], scope)
			if leaving then return end
		end
		if #items < first then return nil end
		return eval(items[#items], scope, tail)
	end

	-- The patterns of a clause. An `or` whose alternatives bind names is a clause for each, with
	-- the guards tried for each too.
	local function alternatives(pattern)
		local guards = isList(pattern, "where")
		local inner = if guards then pattern.items[2] else pattern
		if not isList(inner, "or") then return { pattern } end
		local out, binds = {}, false
		local function look(node)
			local text = name(node)
			if text and text:find("^%??[%a_]") and not ({ _ = 1, ["nil"] = 1, ["true"] = 1, ["false"] = 1, ["or"] = 1 })[text] then binds = true end
			for index, item in node.items do
				if not (index == 1 and node.kind == "list") then look(item) end
			end
		end
		look(inner)
		if not binds then return { pattern } end
		for index = 2, #inner.items do
			if guards then
				local items = table.clone(pattern.items)
				items[2] = inner.items[index]
				table.insert(out, { kind = "list", value = "", items = items, line = 0, column = 0 })
			else
				table.insert(out, inner.items[index])
			end
		end
		return out
	end

	local function caseOf(items, scope, tail, same)
		local values = pack(many(items[2], scope))
		for index = 3, #items, 2 do
			if not items[index + 1] then fail("case without a body") end
			for _, pattern in alternatives(items[index]) do
				local found = child(scope)
				if matchesAll(pattern, values, scope, found, same) then
					return eval(items[index + 1], found, tail)
				end
			end
		end
		if tail == "must" then
			error("no case matched", 0)
		end
		return nil
	end

	local function closure(items, at, scope, tail)
		local parameters = items[at]
		if not parameters or parameters.kind ~= "vector" then fail("fn without parameters") end
		local start = at + 1
		if name(items[start]) == "->" then
			tail = if name(items[start + 1]) and not name(items[start + 1]):find("%?$") and name(items[start + 1]) ~= "any" then "must" else true
			start += 2
		end
		return function(...)
			local given = pack(...)
			local inner = child(scope)
			inner["..."] = nil
			local index, position = 1, 1
			local variadic = false
			while index <= #parameters.items do
				local part
				part, index = typed(parameters.items, index)
				if name(part) == "..." then
					inner["..."] = { value = pack(select(position, spread(given))) }
					variadic = true
				else
					bind(part, given[position], inner, false)
				end
				position += 1
			end
			if not variadic then inner["..."] = false end
			return body(items, start, child(inner), tail)
		end
	end

	-- Runs a loop: `step(scope)` for each turn of the loop that the binding vector describes.
	local function loop(items, first, scope, numeric, step)
		local last = #items
		local stop = nil
		for index = first, last do
			if name(items[index]) == "&until" then
				stop, last = items[index + 1], index - 1
			end
		end
		local function turn(inner)
			steps += 1
			if stop and one(stop, inner) then return false end
			step(child(inner))
			local how = leaving
			leaving = nil
			return how ~= "break"
		end
		if numeric then
			local variable, at = typed(items, first)
			local from, to = one(items[at], scope), one(items[at + 1], scope)
			local by = if at + 2 <= last then one(items[at + 2], scope) else 1
			for value = from, to, by do
				local inner = child(scope)
				bind(variable, value, inner)
				if not turn(inner) then break end
			end
			return
		end
		local names = {}
		local index = first
		while index < last do
			local part
			part, index = typed(items, index)
			table.insert(names, part)
		end
		for key, value in many(items[last], scope) do
			local inner = child(scope)
			bind(names[1], key, inner)
			if names[2] then bind(names[2], value, inner) end
			if not turn(inner) then break end
		end
	end

	-- Where `set` puts a value: a function that does it, with the table and the key known.
	local function target(node, scope)
		local text = name(node)
		local object, key
		if text and not text:find(".", 1, true) then
			local cell = scope[text]
			if not cell or not cell.mutable then fail("cannot set " .. text) end
			return function(value)
				cell.value = value
			end
		elseif text then
			local path, field = text:match("^(.*)%.([^.]*)$")
			object, key = symbol(path, scope), field
		elseif isList(node, ".") then
			object = one(node.items[2], scope)
			for index = 3, #node.items - 1 do
				object = object[one(node.items[index], scope)]
			end
			key = one(node.items[#node.items], scope)
		else
			fail("bad target")
		end
		return function(value)
			object[key] = value
		end
	end

	local function arguments(items, first, scope)
		local values = { n = 0 }
		for index = first, #items do
			if index < #items then
				values.n += 1
				values[values.n] = one(items[index], scope)
			else
				local rest = pack(many(items[index], scope))
				for position = 1, rest.n do
					values[values.n + position] = rest[position]
				end
				values.n += rest.n
			end
		end
		return values
	end

	local function list(items)
		return { kind = "list", value = "", items = items, line = 0, column = 0 }
	end

	local function word(text)
		return { kind = "symbol", value = text, items = {}, line = 0, column = 0 }
	end

	local arithmetic = {
		["+"] = function(a, b) return a + b end, ["-"] = function(a, b) return a - b end,
		["*"] = function(a, b) return a * b end, ["/"] = function(a, b) return a / b end,
		["//"] = function(a, b) return a // b end, ["%"] = function(a, b) return a % b end,
		["^"] = function(a, b) return a ^ b end, [".."] = function(a, b) return a .. b end,
	}
	local comparisons = {
		["="] = function(a, b) return a == b end, ["not="] = function(a, b) return a ~= b end,
		["~="] = function(a, b) return a ~= b end, ["<"] = function(a, b) return a < b end,
		["<="] = function(a, b) return a <= b end, [">"] = function(a, b) return a > b end,
		[">="] = function(a, b) return a >= b end,
	}

	local special = {}
	local function form(names, f)
		for text in names:gmatch("%S+") do special[text] = f end
	end

	form("type-alias comment", function() return nil end)
	-- A macro is `(macro name [param ...] template)`, where the template holds only `,param` and
	-- fresh names such as `x#`.
	form("macro", function(items)
		local parameters, template = items[3].items, items[4]
		local quoted = isList(template, "quasiquote")
		special[name(items[2])] = function(call, scope, tail)
			fresh += 1
			local suffix = "#" .. fresh
			local function fill(node)
				local parameter = if quoted then isList(node, "unquote") and node.items[2] else node
				for index, item in parameters do
					if parameter and name(parameter) == item.value then return call[index + 1] end
				end
				local copy = table.clone(node)
				if node.value:sub(-1) == "#" and #node.value > 1 then copy.value = node.value:sub(1, -2) .. suffix end
				copy.items = {}
				for index, item in node.items do copy.items[index] = fill(item) end
				return copy
			end
			return eval(fill(if quoted then template.items[2] else template), scope, tail)
		end
		return nil
	end)
	form("::", function(items, scope) return one(items[2], scope) end)
	form("do", function(items, scope, tail) return body(items, 2, child(scope), tail) end)
	form("local var", function(items, scope)
		local pattern, at = typed(items, 2)
		if not items[at] or items[at + 1] then fail("local") end
		bindValue(pattern, items[at], scope, scope, name(items[1]) == "var")
		return nil
	end)
	form("let", function(items, scope, tail)
		local inner = child(scope)
		local index = 1
		if not items[2] or items[2].kind ~= "vector" then fail("let") end
		while index <= #items[2].items do
			local pattern
			pattern, index = typed(items[2].items, index)
			if not items[2].items[index] then fail("let") end
			inner = child(inner)
			bindValue(pattern, items[2].items[index], inner, inner, false)
			index += 1
		end
		return body(items, 3, inner, tail)
	end)
	form("set", function(items, scope)
		if #items ~= 3 then fail("set") end
		if items[2].kind == "list" and name(items[2].items[1]) ~= "." then
			local targets = {}
			for _, node in items[2].items do table.insert(targets, target(node, scope)) end
			local values = pack(several(items[3], scope))
			for index, put in targets do put(values[index]) end
		else
			local put = target(items[2], scope)
			put(one(items[3], scope))
		end
		return nil
	end)
	form("tset", function(items, scope)
		local path = { word(".") }
		for index = 2, #items - 1 do table.insert(path, items[index]) end
		local put = target(list(path), scope)
		put(one(items[#items], scope))
		return nil
	end)
	form("if", function(items, scope, tail)
		local index = 2
		while index + 1 <= #items do
			if one(items[index], scope) then return eval(items[index + 1], child(scope), tail) end
			index += 2
		end
		if items[index] then return eval(items[index], child(scope), tail) end
		return nil
	end)
	form("when", function(items, scope, tail)
		if one(items[2], scope) then return body(items, 3, child(scope), tail) end
		return nil
	end)
	form("while", function(items, scope)
		while one(items[2], scope) do
			steps += 1
			if steps > LIMIT then fail("too many steps") end
			body(items, 3, child(scope))
			local how = leaving
			leaving = nil
			if how == "break" then break end
		end
		return nil
	end)
	form("for each", function(items, scope)
		loop(items[2].items, 1, scope, name(items[1]) == "for", function(inner)
			body(items, 3, inner)
		end)
		return nil
	end)
	form("break continue", function(items)
		leaving = name(items[1])
		return nil
	end)
	form("icollect fcollect collect", function(items, scope)
		local out = {}
		local bindings = table.clone(items[2].items)
		for index, node in bindings do
			if name(node) == "&into" then
				out = one(bindings[index + 1], scope)
				table.remove(bindings, index)
				table.remove(bindings, index)
				break
			end
		end
		local head = name(items[1])
		loop(bindings, 1, scope, head == "fcollect", function(inner)
			if head == "collect" then
				local key, value
				if items[4] then
					key, value = one(items[3], inner), one(items[4], inner)
				else
					key, value = eval(items[3], inner, true)
				end
				if key ~= nil and value ~= nil then out[key] = value end
			else
				local value = one(items[3], inner)
				if value ~= nil then table.insert(out, value) end
			end
		end)
		return out
	end)
	form("accumulate faccumulate", function(items, scope, tail)
		local bindings = items[2].items
		local pattern, at = typed(bindings, 1)
		local holder = child(scope)
		bindValue(pattern, bindings[at], scope, holder)
		local listed = pattern.kind == "list"
		loop(bindings, at + 1, holder, name(items[1]) == "faccumulate", function(inner)
			if listed then
				local values = pack(several(items[3], inner))
				for index, node in pattern.items do holder[node.value].value = values[index] end
			else
				holder[pattern.value].value = one(items[3], inner)
			end
		end)
		if listed then
			local values = { n = #pattern.items }
			for index, node in pattern.items do values[index] = holder[node.value].value end
			return spread(values)
		end
		return holder[pattern.value].value
	end)
	form("case", function(items, scope, tail) return caseOf(items, scope, tail, false) end)
	form("match", function(items, scope, tail) return caseOf(items, scope, tail, true) end)
	form("case-try", function(items, scope, tail)
		local last = #items
		local catch = nil
		if isList(items[last], "catch") then
			catch, last = items[last].items, last - 1
		end
		local values = pack(many(items[2], scope))
		for index = 3, last, 2 do
			local found = child(scope)
			if not matchesAll(items[index], values, scope, found, false) then
				if not catch then return spread(values) end
				for at = 2, #catch, 2 do
					local caught = child(scope)
					if matchesAll(catch[at], values, scope, caught, false) then
						return eval(catch[at + 1], caught, tail)
					end
				end
				return nil
			end
			scope = found
			if index + 1 == last then return eval(items[last], scope, tail) end
			values = pack(many(items[index + 1], scope))
		end
		return fail("case-try")
	end)
	form("fn", function(items, scope)
		local at = 2
		if name(items[at]) == "@native" then at += 1 end
		local text = name(items[at])
		if not text then return closure(items, at, scope, true) end
		text = text:gsub("<.*$", "")
		local path, separator, field = text:match("^(.*)([.:])([^.:]*)$")
		if path then
			local object = symbol(path, scope)
			local f = closure(items, at + 1, scope, true)
			if separator == ":" then
				local inner = child(scope)
				local method = closure(items, at + 1, inner, true)
				f = function(self, ...)
					inner.self = { value = self }
					return method(...)
				end
			end
			object[field] = f
			return nil
		end
		local cell = { value = nil }
		scope[text] = cell
		cell.value = closure(items, at + 1, scope, true)
		return cell.value
	end)
	form("hashfn", function(items, scope)
		return function(...)
			local given = pack(...)
			local inner = child(scope)
			inner["$1"] = { value = nil }
			for index = 1, given.n do inner["$" .. index] = { value = given[index] } end
			inner["$..."] = { value = given }
			return eval(items[2], inner, true)
		end
	end)
	form("values", function(items, scope)
		return spread(arguments(items, 2, scope))
	end)
	form("pick-values", function(items, scope)
		local count = one(items[2], scope)
		local values = pack(many(items[3], scope))
		values.n = count
		return spread(values)
	end)
	form("and or", function(items, scope)
		local all = name(items[1]) == "and"
		local value = all
		for index = 2, #items do
			value = one(items[index], scope)
			if all ~= (if value then true else false) then return value end
		end
		return value
	end)
	form("not", function(items, scope) return not one(items[2], scope) end)
	form("# length", function(items, scope) return #one(items[2], scope) end)
	form("+ - * / // % ^ ..", function(items, scope)
		local head = name(items[1])
		if #items == 1 then return if head == "+" then 0 elseif head == "*" then 1 elseif head == ".." then "" else fail("operands") end
		local values = {}
		for index = 2, #items do values[index - 1] = one(items[index], scope) end
		if #items == 2 then
			return if head == "-" then -values[1] elseif head == "/" then 1 / values[1] else values[1]
		end
		if head == ".." or head == "^" then
			local value = values[#items - 1]
			if head == "^" and #items > 3 then fail("^") end
			for index = #items - 2, 1, -1 do value = arithmetic[head](values[index], value) end
			return value
		end
		local value = values[1]
		for index = 2, #items - 1 do value = arithmetic[head](value, values[index]) end
		return value
	end)
	form("= not= ~= < <= > >=", function(items, scope)
		if #items < 3 then fail("operands") end
		local test = comparisons[name(items[1])]
		local left = one(items[2], scope)
		for index = 3, #items do
			local right = one(items[index], scope)
			if not test(left, right) then return false end
			left = right
		end
		return true
	end)
	form(".", function(items, scope)
		local value = one(items[2], scope)
		for index = 3, #items do value = value[one(items[index], scope)] end
		return value
	end)
	form("?.", function(items, scope)
		local value = one(items[2], scope)
		for index = 3, #items do
			if value == nil then return nil end
			value = value[one(items[index], scope)]
		end
		return value
	end)
	form(":", function(items, scope)
		local object = one(items[2], scope)
		local method = object[one(items[3], scope)]
		return method(object, spread(arguments(items, 4, scope)))
	end)
	local function thread(step, first, atEnd)
		if step.kind ~= "list" or isList(step, "hashfn") or isList(step, "fn") then return list({ step, first }) end
		local items = table.clone(step.items)
		table.insert(items, if atEnd then #items + 1 else 2, first)
		return list(items)
	end
	form("-> ->>", function(items, scope, tail)
		local node = items[2]
		for index = 3, #items do node = thread(items[index], node, name(items[1]) == "->>") end
		return eval(node, scope, tail)
	end)
	form("-?> -?>>", function(items, scope)
		local value = one(items[2], scope)
		for index = 3, #items do
			if value == nil then return nil end
			local inner = child(scope)
			inner[" step"] = { value = value }
			value = one(thread(items[index], word(" step"), name(items[1]) == "-?>>"), inner)
		end
		return value
	end)
	form("doto", function(items, scope)
		local inner = child(scope)
		local value = one(items[2], scope)
		inner[" step"] = { value = value }
		for index = 3, #items do eval(thread(items[index], word(" step"), false), inner) end
		return value
	end)

	-- Every value of a call, `values` or `...`, and one of anything else.
	function many(node, scope)
		if name(node) == "..." then return eval(node, scope) end
		if isList(node) then
			local head = name(node.items[1])
			if not head or not special[head] or head == ":" or head == "values" or head == "pick-values" or head == "->" or head == "->>" then
				return eval(node, scope)
			end
		end
		return one(node, scope)
	end

	-- Whether a branch of an if or when gives values with values.
	local function valuesInBranch(node)
		if isList(node, "if") then
			for index = 3, #node.items do
				if (index % 2 == 1 or index == #node.items) and valuesInBranch(node.items[index]) then return true end
			end
		elseif isList(node, "when") then
			return valuesInBranch(node.items[#node.items])
		end
		return isList(node, "values")
	end

	-- The values for several names, which may also come from an accumulate with several, or from
	-- an if or when with values in a branch.
	function several(node, scope)
		if isList(node, "accumulate") or isList(node, "faccumulate") then return eval(node, scope, true) end
		if (isList(node, "if") or isList(node, "when")) and valuesInBranch(node) then return eval(node, scope) end
		return many(node, scope)
	end

	function eval(node, scope, tail)
		steps += 1
		if steps > LIMIT then fail("too many steps") end
		if node.kind == "symbol" then
			return symbol(node.value, scope)
		elseif node.kind == "number" then
			local text = node.value
			return if text == ".inf" then math.huge elseif text == "-.inf" then -math.huge
				elseif text:sub(-4) == ".nan" then 0 / 0 else tonumber((text:gsub("_", "")))
		elseif node.kind == "string" then
			return node.value
		elseif node.kind == "vector" then
			local values = arguments(node.items, 1, scope)
			values.n = nil
			return values
		elseif node.kind == "map" then
			local out = {}
			local index = 1
			while index <= #node.items do
				local key = node.items[index]
				local item = node.items[index + 1]
				if not item then fail("map") end
				local value = one(item, scope)
				out[if name(key) == ":" then item.value else one(key, scope)] = value
				index += 2
			end
			return out
		end
		local items = node.items
		if #items == 0 then fail("()") end
		local head = name(items[1])
		if head and special[head] then
			if tail then return special[head](items, scope, tail) end
			return special[head](items, scope, nil)
		end
		local object, method = nil, nil
		if head then object, method = head:match("^(.+):([^:]+)$") end
		if object then
			object = symbol(object, scope)
			return object[method](object, spread(arguments(items, 2, scope)))
		end
		local f = one(items[1], scope)
		return f(spread(arguments(items, 2, scope)))
	end

	return body(forms, 1, {}, true)
end

return run
