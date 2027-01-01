import json

TEXT = """
Report what each customer bought.

`main FILE` reads the JSON file FILE, an array of orders:

    {"id": "A1", "customer": "ana", "paid_at": "2026-01-05",
     "discount": 10, "items": [{"sku": "pen", "qty": 2, "price": 150}]}

`price` is in cents, for one item. `discount` is a whole percentage off the order; it can be `null` or absent, which means none. `paid_at` can be `null` or absent, which means that the order is not paid. The total of an order is the sum of `qty * price` less the discount, rounded down to a whole cent.

Print one line for each customer, by paid total, largest first, then by name in byte order: `NAME paid $D.CC open $D.CC orders N`. `paid` and `open` are the totals of the customer's paid and unpaid orders, always with two digits of cents. `N` counts both.

Then print `best seller: SKU (N)`, the item with the largest total quantity over all orders, paid or not. On a tie take the first in byte order. With no items at all, print `best seller: none`.
"""


def order(id, customer, items, **rest):
    return {"id": id, "customer": customer, "items": [dict(zip(("sku", "qty", "price"), i)) for i in items], **rest}


SAMPLE = (["orders.json"], {"orders.json": json.dumps([
    order("A1", "ana", [("pen", 2, 150), ("ink", 1, 999)], paid_at="2026-01-05", discount=10),
    order("A2", "bo", [("pad", 3, 250)], paid_at=None, discount=None),
    order("A3", "ana", [("pad", 1, 250)]),
], indent=1) + "\n"})


def solve(args, files):
    who, sold = {}, {}
    for o in json.loads(files[args[0]]):
        row = who.setdefault(o["customer"], [0, 0, 0])
        for i in o["items"]:
            sold[i["sku"]] = sold.get(i["sku"], 0) + i["qty"]
        total = sum(i["qty"] * i["price"] for i in o["items"]) * (100 - (o.get("discount") or 0)) // 100
        row[0 if o.get("paid_at") else 1] += total
        row[2] += 1
    out = [f"{n} paid ${p // 100}.{p % 100:02} open ${q // 100}.{q % 100:02} orders {c}"
           for n, (p, q, c) in sorted(who.items(), key=lambda w: (-w[1][0], w[0]))]
    best = min(sold, key=lambda s: (-sold[s], s), default=None)
    out.append(f"best seller: {best} ({sold[best]})" if best else "best seller: none")
    return "\n".join(out) + "\n", 0


def cases(rng):
    yield ["o.json"], {"o.json": "[]"}
    yield ["o.json"], {"o.json": json.dumps([order("1", "zed", [])])}
    yield ["o.json"], {"o.json": json.dumps([order("1", "b", [("x", 1, 5)], paid_at="d"), order("2", "a", [("w", 1, 5)], paid_at="d"),
                                              order("3", "B", [("v", 1, 5)], paid_at="d")])}
    yield ["o.json"], {"o.json": json.dumps([order("1", "a", [("x", 1, 99)], paid_at="d", discount=33), order("2", "a", [("x", 3, 1)], discount=100)])}
    yield ["o.json"], {"o.json": json.dumps([order("1", "a", [("x", 1000, 123456)], paid_at="d", discount=7)])}
    for _ in range(4):
        orders = []
        for n in range(rng.randrange(5, 25)):
            items = [(rng.choice(["pen", "pad", "ink", "cap"]), rng.randrange(1, 9), rng.randrange(1, 5000)) for _ in range(rng.randrange(0, 4))]
            rest = {k: v for k, v in (("paid_at", rng.choice([None, "2026-01-02"])), ("discount", rng.choice([None, 0, 5, 33]))) if rng.random() < .7}
            orders.append(order(str(n), rng.choice(["ana", "bo", "cy", "di"]), items, **rest))
        yield ["o.json"], {"o.json": json.dumps(orders)}
