--!nonstrict
-- Makes a failing program smaller. `fails(text)` says whether a program still fails.
local prefixes = { hashfn = "#", quasiquote = "`", unquote = "," }

local function text(node, separator)
	if node.kind == "string" then
		return '"' .. node.value:gsub('[%c"\\]', function(c) return ("\\%03d"):format(c:byte()) end) .. '"'
	elseif #node.items == 0 and (node.kind == "symbol" or node.kind == "number") then
		return node.value
	end
	local out = {}
	for index, item in node.items do out[index] = text(item, separator) end
	local prefix = #out == 2 and node.kind == "list" and prefixes[node.items[1].value]
	if prefix then return prefix .. out[2] end
	local open, close = "(", ")"
	if node.kind == "vector" then open, close = "[", "]" elseif node.kind == "map" then open, close = "{", "}" end
	return open .. table.concat(out, separator) .. close
end

-- The source of some forms, with `separator`, a space or a line break, inside them.
local function program(forms, separator)
	local out = {}
	for index, node in forms do out[index] = text(node, separator or " ") end
	return table.concat(out, "\n") .. "\n"
end

local function shrink(forms, fails)
	local root = { kind = "list", value = "", items = forms }
	local function attempt() return fails(program(root.items)) end
	local changed = true
	local leaves = {}
	for _, value in { "nil", "1", "true" } do
		table.insert(leaves, { kind = if value == "1" then "number" else "symbol", value = value, items = {} })
	end
	table.insert(leaves, { kind = "vector", value = "", items = {} })
	local function visit(node)
		-- Runs of items, longest first.
		local size = math.max(1, #node.items // 2)
		while size >= 1 do
			local at = #node.items - size + 1
			while at >= 1 do
				local before = node.items
				local items = {}
				for index, item in before do
					if index < at or index >= at + size then table.insert(items, item) end
				end
				node.items = items
				if attempt() then
					changed = true
					at = math.min(at, #items - size + 1)
				else
					node.items = before
					at -= 1
				end
			end
			size = if size > 2 then size // 2 else size - 1
		end
		for index = 1, #node.items do
			local item = node.items[index]
			if not item then break end
			if #item.items > 0 then
				-- One of the item's own items in its place, or a value.
				local function put(other)
					node.items = table.clone(node.items)
					node.items[index] = other
					if attempt() then
						changed = true
						return true
					end
					node.items[index] = item
					return false
				end
				local replaced = false
				for _, leaf in leaves do
					if put(leaf) then replaced = true break end
				end
				if not replaced then
					for _, inner in item.items do
						if inner.kind ~= "symbol" or not inner.value:find("[&:]$") then
							if put(inner) then break end
						end
					end
				end
				visit(node.items[index])
			end
		end
	end
	while changed do
		changed = false
		visit(root)
	end
	return program(root.items)
end

return { shrink = shrink, text = program }
