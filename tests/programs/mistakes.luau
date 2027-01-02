-- Plants mistakes in random programs, and checks that the compiler reports each of them and nothing
-- that only follows from one.
--
--   luau tests/programs/mistakes.luau                 what scripts/test.sh runs: seeds 1 to 150
--   luau tests/programs/mistakes.luau -a 5000 2000    2000 programs from seed 5000
local taro = require("../../src/taro")
local generate = require("./generate")

local function errors(text: string): {string}
	local compiled, raised = pcall(taro.compile, text, "program.taro")
	if compiled then
		return {}
	end
	local found = {}
	for line in tostring(raised):gmatch("[^\n]+") do
		table.insert(found, line)
	end
	return found
end

-- The tokens of a program that `kind` names: closing brackets, opening ones, or the heads of forms.
-- Generated strings hold no brackets but those of \" and the like, so the text is enough.
local patterns = { closing = "()[%)%]}]()", opening = "()[%(%[{]()", head = "%(()[%a][%w_%-!]*()" }
local function places(text: string, kind: string): {{number}}
	local found = {}
	local plain = text:gsub('"[^"\n]*"', function(quoted) return ("~"):rep(#quoted) end)
	for first, after in plain:gmatch(patterns[kind]) do
		table.insert(found, { first, after - 1 })
	end
	return found
end

local wrong = { [")"] = "]", ["]"] = "}", ["}"] = ")" }
-- Ways to make one mistake: what it changes, and the text in its place.
local slips = {
	{ "a closing bracket is missing", "closing", function(_) return "" end },
	{ "a closing bracket is there twice", "closing", function(found) return found .. found end },
	{ "a closing bracket is of another kind", "closing", function(found) return wrong[found] end },
	{ "an opening bracket is missing", "opening", function(_) return "" end },
	{ "a name is misspelled", "head", function(found) return found .. "zz" end },
}

-- Forms with one mistake each, which go between the forms of a program, and their errors.
local planted = {
	{ "(print (missing-one 1))", ":9: unknown name missing-one" },
	{ "(fn planted-two [xs: {n: number}] xs)", ":23: expected a record field such as :name; a field is written :n number" },
	-- The ) too many comes before the missing one, since in the other order they make up for each other.
	{ "(fn planted-three [x]\n  (print x)))", nil },
	{ "(fn planted-four [x]\n  (print x)", ":1: unclosed list, expected )" },
	{ "(print 1 [2 3)", ":14: unexpected ), expected ]" },
}

local first, count = ...
local start, total = tonumber(first) or 1, tonumber(count) or 150
local failures, ran = 0, 0
local function expect(seed: number, what: string, text: string, found: {string}, right: boolean)
	ran += 1
	if not right then
		failures += 1
		print(("seed %d, %s\n%s\n%s"):format(seed, what, table.concat(found, "\n"), text))
		if failures == 5 then
			error("5 programs failed, and the rest did not run", 0)
		end
	end
end
for seed = start, start + total - 1 do
	local text = generate(seed)
	math.randomseed(seed)
	for _, slip in slips do
		local all = places(text, slip[2])
		local at = all[math.random(#all)]
		local changed = text:sub(1, at[1] - 1) .. slip[3](text:sub(at[1], at[2])) .. text:sub(at[2] + 1)
		local found = errors(changed)
		-- Without a head's name or with other brackets, a few programs are still right.
		expect(seed, slip[1], changed, found, #found <= 1)
	end
	local lines = text:split("\n")
	local out, wanted, line = {}, {}, 1
	local next = 1
	for index, form in lines do
		-- Between two forms, a mistake.
		if next <= #planted and form:sub(1, 1) == "(" and math.random(2) == 1 then
			local mistake, message = planted[next][1], planted[next][2]
			message = if message then ":" .. line .. message
				else (":%d:13: unexpected ); (fn planted-three ...) at %d:1 already ended at %d:12"):format(line + 1, line, line + 1)
			table.insert(wanted, "program.taro" .. message)
			table.insert(out, mistake)
			line += #mistake:split("\n")
			next += 1
		end
		out[#out + 1] = form
		line += 1
	end
	local changed = table.concat(out, "\n")
	local found = errors(changed)
	expect(seed, ("%d mistakes, expected\n%s\n\ngot"):format(#wanted, table.concat(wanted, "\n")), changed, found,
		table.concat(found, "\n") == table.concat(wanted, "\n"))
end
if failures > 0 then
	error(("%d of %d programs failed"):format(failures, ran), 0)
end
print(("%d programs with mistakes passed"):format(ran))
