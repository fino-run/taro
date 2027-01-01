-- Runs random programs through the compiler and compares what each gives with what
-- interpret.luau says it should give.
--
--   luau tests/programs/run.luau                 what scripts/test.sh runs: seeds 1 to 400
--   luau tests/programs/run.luau -a 5000 20000   20000 programs from seed 5000
--   luau tests/programs/run.luau -a print 1 200  write small programs, for `taro check`
--
-- A failure prints the seed and the smallest program found that fails in the same way.

-- The run without arguments starts no program after this many seconds, and says how many ran.
-- It takes about 12 seconds.
local SECONDS = 30
local taro = require("../../src/taro")
local Reader = require("../../src/reader")
local Format = require("../../src/format")
local generate = require("./generate")
local interpret = require("./interpret")
local shrink = require("./shrink")

local function view(value, depth: number?): string
	if value ~= value then
		return "nan"
	elseif type(value) == "function" then
		return "function"
	elseif type(value) ~= "table" then
		return if type(value) == "string" then ("%q"):format(value) else tostring(value)
	elseif (depth or 0) > 8 then
		return "..."
	end
	local out = {}
	for key, item in pairs(value) do
		table.insert(out, view(key) .. "=" .. view(item, (depth or 0) + 1))
	end
	table.sort(out)
	return "{" .. table.concat(out, " ") .. "}"
end

local function load(code: string, names)
	local chunk, message = loadstring(code)
	if not chunk then
		error("Luau rejects the code: " .. tostring(message), 0)
	end
	return if names then setfenv(chunk, setmetatable(names, { __index = getfenv() })) else chunk
end

local function bindsAgain(forms): boolean
	local bound = {}
	for _, form in forms do
		local head = form.items[1].value
		local pattern = if head == "local" or head == "var" or head == "fn" then { form.items[2] } else {}
		while #pattern > 0 do
			local node = table.remove(pattern)
			for _, item in node.items do table.insert(pattern, item) end
			local name = node.value:match("^[%a_][^:<]*")
			if node.kind == "symbol" and name and name ~= "_" then
				if bound[name] then return true end
				bound[name] = true
			end
		end
	end
	return false
end

-- Ways to run a program, each of which has to give the same value.
local ways = {
	{ "compiled", function(text, _)
		return load(taro.compile(text, "program.taro"))()
	end },
	-- Each form is an entry of a REPL session, where binding a name again changes it for the
	-- functions of earlier entries too, so only programs that bind each name once.
	{ "in the REPL", function(_, forms)
		if bindsAgain(forms) then
			return nil, true
		end
		local session = { bindings = {}, macros = {} }
		local values = {}
		local result
		for _, form in forms do
			result = load(taro.compile(shrink.text({ form }), "program.taro", { repl = session }), { __taro_repl = values })()
		end
		return result
	end },
}

-- Where the statements and clauses of a form start.
local bodies = { ["do"] = 2, when = 3, let = 3, case = 4, match = 4, ["for"] = 3, each = 3, ["while"] = 3, fn = 4 }

-- The text of a form with each statement and clause on its own line.
local function spaced(node): string
	if #node.items == 0 then
		return (shrink.text({ node }):gsub("\n$", ""))
	end
	local start = node.kind == "list" and bodies[node.items[1].value]
	local copy = table.clone(node)
	copy.items = {}
	for index, item in node.items do
		local before = if start and index >= start and item.kind == "list" then "\n" else ""
		copy.items[index] = { kind = "symbol", value = before .. spaced(item), items = {} }
	end
	return (shrink.text({ copy }):gsub("\n$", ""))
end

-- An error names the line of its statement, or of a form around it where Luau has one line for
-- both. Each `(t 3 x)` that the program runs says what line it is on. Gives how that fails and
-- the details, or nil.
local function wrongLine(forms): (string?, string?)
	local out = {}
	for index, form in forms do
		local name = form.items[2] and form.items[2].value
		out[index] = if name and (name == "t" or name:sub(1, 2) == "t<") then "(local t _G.at)" else spaced(form)
	end
	local text = table.concat(out, "\n")
	local lines = {}
	local function visit(node, around, from: number)
		local head = node.kind == "list" and node.items[1] and node.items[1].value
		local own = { node.line }
		if head and head:find("^%-%??>") then
			-- Each step becomes a form around the steps before it.
			for _, step in node.items do table.insert(own, step.line) end
		end
		own.around = around
		if head == "t" and #node.items == 3 then
			lines[tonumber(node.items[2].value)] = { forms = own, from = from, to = node.line }
		end
		for index, item in node.items do
			visit(item, own, if bodies[head] and index >= bodies[head] then item.line else from)
		end
	end
	local function allowed(place, line: number): boolean
		local forms = place.forms
		while forms and not table.find(forms, line) do forms = forms.around end
		return forms ~= nil or line >= place.from and line <= place.to
	end
	for _, form in Reader.read(text, "program.taro") do visit(form, nil, form.line) end
	local code, map = taro.compileWithMap(text, "program.taro")
	local ran = {}
	local ended, message = pcall(load(code, { _G = { at = function(number, value)
		ran[number] = debug.info(2, "l")
		return value
	end } }))
	if not ended then
		return "error while checking lines", tostring(message)
	end
	for number, line in ran do
		local named = taro.locate(map, line, 1)
		if lines[number] and not allowed(lines[number], named) then
			return "a line of the source is wrong", ("line %d for (t %s ...) in\n%s"):format(named, tostring(number), text)
		end
	end
	return nil
end

-- What is wrong with a program: nil, or how it fails and the details.
local function problem(text: string): (string?, string?)
	local forms
	local valid, expected = pcall(function()
		forms = Reader.read(text, "program.taro")
		return view(interpret(forms))
	end)
	if not valid and tostring(expected):find("too many steps") then
		return "too long", nil
	end
	for _, way in ways do
		local ran, value, skipped = pcall(function()
			local result, skip = way[2](text, forms)
			return view(result), skip
		end)
		if skipped then
			continue
		elseif not valid then
			-- Both fail where the program itself is wrong, which is a mistake in the generator.
			return if ran then "only the interpreter fails" else "invalid", tostring(expected)
		elseif not ran then
			return way[1] .. ": error", tostring(value)
		elseif value ~= expected then
			return way[1] .. ": wrong value", ("expected %s\n     got %s"):format(expected, value)
		end
	end
	local kind, detail = wrongLine(forms)
	if kind then
		return kind, detail
	end
	-- Line breaks in other places, which the formatter keeps, do not change what is read.
	local formatted = Format.format(shrink.text(forms, "\n"), "program.taro")
	if shrink.text(Reader.read(formatted, "program.taro")) ~= shrink.text(forms) then
		return "formatting changes the program", formatted
	elseif Format.format(formatted, "program.taro") ~= formatted then
		return "formatting again changes the text", formatted
	end
	return nil, nil
end

-- Error text without positions and names, to tell one kind of error from another.
local function class(detail: string?): string
	return (tostring(detail):gsub('%[string "[^"]*"%]', ""):gsub("%d+", "0"))
end

local first, count = ...
if first == "print" then
	local _, from, to = ...
	for seed = tonumber(from) :: number, tonumber(to) :: number do
		print(("; seed %d"):format(seed))
		print(generate(seed, true))
	end
	return
end
local start, total = tonumber(first) or 1, tonumber(count) or 400
local began = os.clock()
local ran, failures, long = 0, 0, 0
for seed = start, start + total - 1 do
	if not first and os.clock() - began > SECONDS then
		break
	end
	ran += 1
	local text = generate(seed)
	local kind, detail = problem(text)
	if kind == "too long" then
		-- A few programs run for long, and are left out.
		long += 1
	elseif kind then
		failures += 1
		local wanted = if kind:find("error") then class(detail) else nil
		local small = if kind == "invalid" then text else shrink.shrink(Reader.read(text, "program.taro"), function(candidate)
			local other, message = problem(candidate)
			return other == kind and (wanted == nil or class(message) == wanted)
		end)
		local _, reason = problem(small)
		print(("seed %d, %s\n%s\n%s"):format(seed, kind, tostring(reason), small))
		if failures == 5 then
			error("5 programs failed, and the rest did not run", 0)
		end
	end
end
if failures > 0 then
	error(("%d of %d programs failed"):format(failures, ran), 0)
elseif long > ran / 50 then
	error(("%d of %d programs ran for too long"):format(long, ran), 0)
end
print(("%d generated programs passed, and %d that run for long were left out"):format(ran - long, long))
