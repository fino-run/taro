import json
import re

TEXT = """
Fill in a text template.

`main TEMPLATE DATA` reads the file TEMPLATE and the JSON file DATA, which holds an object, and prints the template with its tags replaced. Everything outside tags stays as it is.

- `{{path}}` is replaced by a value. A path is one or more keys joined with `.`, such as `user.name`. A key is letters, digits and `_`. Strings are printed as they are, whole numbers in digits, booleans as `true` or `false`.
- `{{#path}}...{{/path}}` is a section. If the value is an array, the text inside is printed once for each item. If it is an object, once, with that object as the item. If it is `true`, once. If it is `false` or not there, not at all.
- Inside a section over an array or an object, the first key of a path is looked up in the item, if the item is an object that has it, and otherwise further out. `{{.}}` is the item itself. Sections nest.
- Spaces directly inside the braces do not count: `{{ name }}` is `{{name}}`.

Every `{{` in a template starts a correct tag, and sections are closed in the right order. The data holds no `null`, no empty arrays or objects, and only whole numbers.

If a `{{path}}` that is to be printed has no value, or its value is an array or an object, print nothing but `no value: PATH` for the first such tag, and exit with code 1.

The output is exactly the filled template, with no newline added.
"""
SAMPLE = (["page.txt", "data.json"], {
    "page.txt": "Hello {{user.name}}!\n{{#items}}\n- {{ name }} x{{qty}} for {{user.name}}{{#tags}} [{{.}}]{{/tags}}\n{{/items}}\n{{#vip}}Thanks.{{/vip}}\n",
    "data.json": json.dumps({"user": {"name": "Ana"}, "vip": True, "items": [{"name": "pen", "qty": 2, "tags": ["new", "blue"]}, {"name": "ink", "qty": 1}]}) + "\n"})


def solve(args, files):
    parts = re.split(r"\{\{\s*([^}]*?)\s*\}\}", files[args[0]])

    def find(path, scopes):
        if path == ".":
            return scopes[-1]
        first, *rest = path.split(".")
        v = next((s[first] for s in reversed(scopes) if isinstance(s, dict) and first in s), None)
        for k in rest:
            v = v.get(k) if isinstance(v, dict) else None
        return v

    def fill(i, end, scopes):
        out = ""
        while i < end:
            if i % 2 == 0:
                out += parts[i]
            elif parts[i][0] == "#":
                path, depth, j = parts[i][1:].strip(), 1, i
                while depth:
                    j += 2
                    depth += {"#": 1, "/": -1}.get(parts[j][0], 0)
                v = find(path, scopes)
                for item in v if isinstance(v, list) else [v] if isinstance(v, dict) else [None] if v is True else []:
                    out += fill(i + 1, j, scopes if v is True else scopes + [item])
                i = j
            else:
                v = find(parts[i], scopes)
                if v is None or isinstance(v, (dict, list)):
                    raise LookupError(parts[i])
                out += {True: "true", False: "false"}[v] if isinstance(v, bool) else str(v)
            i += 1
        return out
    try:
        return fill(0, len(parts), [json.loads(files[args[1]])]), 0
    except LookupError as e:
        return f"no value: {e.args[0]}\n", 1


def cases(rng):
    data = {"a": {"b": {"c": 7}}, "name": "top", "yes": True, "no": False, "zero": 0, "nums": [3, 1, 2], "flags": [True, False], "grid": [[1, 2], [3]],
            "people": [{"name": "Ana", "pets": [{"name": "Rex"}, {"kind": "cat"}]}, {"name": "Bo", "a": {"b": 1}}], "s_1": "100% {x} \\1 %d"}
    for t in ["", "no tags { } %1\n", "{{a.b.c}}{{zero}}{{yes}}{{no}}", "{{#nums}}<{{.}}>{{/nums}}", "{{#no}}x{{missing}}{{/no}}{{#gone}}y{{/gone}}{{#yes}}{{name}}{{/yes}}",
              "{{#a}}{{b.c}}{{#b}}{{c}}{{name}}{{/b}}{{/a}}", "{{#people}}{{name}}:{{#pets}} {{name}}{{#kind}}{{/kind}}{{/pets}};{{/people}}\n",
              "{{s_1}} {{ s_1 }}\n\n", "a{{name.x}}", "{{people}}", "{{#people}}{{a.b.c}}{{/people}}", "{{#grid}}({{#.}}{{.}},{{/.}}){{/grid}}",
              "{{#flags}}{{.}} {{/flags}}", "x {{#people}}{{#pets}}{{kind}}{{/pets}}{{/people}}",
              "{{#people}}{{#people}}{{name}}{{/people}}|{{/people}}"]:
        yield ["t", "d"], {"t": t, "d": json.dumps(data)}
