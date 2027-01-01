TEXT = """
Keep stock for a warehouse.

`main FILE` reads the file FILE, one command on each line, and runs them in order. Words are separated by single spaces. Quantities are whole numbers above zero, written in digits. Skip empty lines.

- `receive SKU QTY` adds to the stock.
- `reserve ORDER SKU QTY` sets stock aside for an order. An order can reserve several SKUs, and the same one more than once, which adds up.
- `release ORDER` gives back all that an order has set aside. The order is then gone.
- `ship ORDER` takes what the order has set aside out of the stock. The order is then gone.
- `show` prints a line for each SKU ever received, in byte order: `SKU stock S free F`. S counts what is there, set aside or not. F is what is not set aside. If no SKU was ever received, it prints `empty`.

A command that fails changes nothing and prints `line N: ` and the reason, where N counts all lines from 1. Check in this order:

- `unknown command WORD`, for the first word
- `bad arguments`, when the number of words is wrong or a quantity is not valid
- `unknown sku SKU`, for `reserve` of a SKU that was never received
- `only F free`, for `reserve` of more than is free
- `unknown order ORDER`, for `release` and `ship`

When all commands have run, print `open orders: ` and the orders that still have something set aside, in the order of their first `reserve` that worked, separated by `, `. Print `open orders: none` if there are none. An order name that was shipped or released can be used again, and then counts as new.
"""
SAMPLE = (["cmds.txt"], {"cmds.txt": "receive bolt 10\nreserve A bolt 4\nreserve B bolt 7\nreserve B bolt 2\nshow\nship A\n\nrelease C\nshow\n"})


def solve(args, files):
    stock, orders, out = {}, {}, []
    free = lambda s: stock[s] - sum(o.get(s, 0) for o in orders.values())
    count = lambda w: w.isascii() and w.isdigit() and int(w) > 0

    def run(w):
        size = {"receive": 3, "reserve": 4, "release": 2, "ship": 2, "show": 1}.get(w[0])
        if not size:
            return f"unknown command {w[0]}"
        if len(w) != size or size > 2 and not count(w[-1]):
            return "bad arguments"
        if w[0] == "receive":
            stock[w[1]] = stock.get(w[1], 0) + int(w[2])
        elif w[0] == "reserve":
            if w[2] not in stock:
                return f"unknown sku {w[2]}"
            if int(w[3]) > free(w[2]):
                return f"only {free(w[2])} free"
            o = orders.setdefault(w[1], {})
            o[w[2]] = o.get(w[2], 0) + int(w[3])
        elif w[0] == "show":
            out.extend([f"{s} stock {stock[s]} free {free(s)}" for s in sorted(stock)] or ["empty"])
        else:
            if w[1] not in orders:
                return f"unknown order {w[1]}"
            for s, n in orders.pop(w[1]).items():
                stock[s] -= n if w[0] == "ship" else 0

    for n, line in enumerate(files[args[0]].split("\n"), 1):
        error = line and run(line.split(" "))
        if error:
            out.append(f"line {n}: {error}")
    return "".join(x + "\n" for x in out) + "open orders: " + (", ".join(orders) or "none") + "\n", 0


def cases(rng):
    yield ["c"], {"c": ""}
    yield ["c"], {"c": "show\nshow now\nsho\nreceive a\nreceive a 0\nreceive a -1\nreceive a 1.5\nreceive a x\nreserve A a 1\nreserve A a\nship\nshow\n"}
    yield ["c"], {"c": "receive a 5\nreserve Z a 2\nreserve A a 1\nreserve Z a 1\nrelease Z\nreserve Z a 4\nreserve Z a 5\nshow\n"}
    yield ["c"], {"c": "receive b 1\nreceive B 2\nreceive a-1 3\nreceive a 4\nreserve X a 9\nship X\nrelease X\nshow\n"}
    yield ["c"], {"c": "receive a 5\nreceive b 5\nreserve 10 a 5\nreserve 10 b 1\nreserve 9 a 1\nship 10\nreserve 9 a 1\nreserve 9 b 4\nshow\nreceive a 1\nreserve 10 a 1"}
    for _ in range(4):
        sku, name, lines = lambda: rng.choice("abc"), lambda: rng.choice("PQRS"), []
        for _ in range(40):
            lines.append(rng.choice([f"receive {sku()} {rng.randrange(1, 9)}", f"reserve {name()} {sku()} {rng.randrange(1, 6)}",
                                     f"reserve {name()} {sku()} {rng.randrange(1, 6)}", f"ship {name()}", f"release {name()}", "show", ""]))
        yield ["c"], {"c": "\n".join(lines) + "\n"}
