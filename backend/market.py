"""ReverseMenu catalog, fulfilment and historical reporting."""

import re, time, math, json, hashlib, secrets
from collections import Counter
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException


def require(ok, msg):
    if not ok:
        raise HTTPException(400, msg)


def owned(b, t, u):
    return [x for x in b.rows(t) if x.get("students") == u]


def notify(b, u, text):
    if not u.startswith("seed"):
        b.put("notifications", users=u, text=text, read=False, at=time.time())


def record(b, order):
    if order.get("sim"):
        return
    status = order["status"]
    b.put("order_status_history", orders=order["id"], status=status, at=time.time())
    notify(b, order["students"], f"{order['food']} · {status}")
    if status == "Delivered":
        b.sql(
            "update orders set data=? where id=?",
            (json.dumps(dict(order, completed=time.time())), order["id"]),
        )


def points(b):
    for campus in b.rows("campuses"):
        for label in ["Hostel gate", "Cafeteria entrance", "Main gate"]:
            b.put(
                "pickup_points",
                id=campus["id"] + "/" + label,
                campuses=campus["id"],
                label=label,
            )


def deadline(d):
    now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    target = now.replace(
        hour=d["hour"], minute=d.get("minute", 0), second=0, microsecond=0
    )
    if target <= now:
        target += timedelta(days=1)
    return target.timestamp()


def available(o):
    return (
        o["status"] in ("Open", "Confirmed")
        and not o.get("dispatched")
        and o["expires"] > time.time()
        and len(o["buyers"]) < o.get("capacity", o["minimum"])
    )


def active(c):
    return bool(c["members"]) and c.get("expires", math.inf) > time.time()


def norm(text):
    return (
        " ".join(
            re.sub(
                r"\b(spicy|fried|combo|meal|with gravy)\b", "", text.casefold()
            ).split()
        )
        or text.casefold()
    )


def details(d):
    require(
        isinstance(d.get("allergy", ""), str) and len(d.get("allergy", "")) <= 300,
        "Please enter all restrictions in up to 300 characters",
    )
    q = int(d.get("quantity", 1))
    place = d.get("point", "Hostel gate")
    require(
        1 <= q <= 20
        and place in ["Hostel gate", "Cafeteria entrance", "Main gate", "Delivery"],
        "Choose a valid location and quantity",
    )
    return dict(
        quantity=q,
        point=place,
        allergy=d.get("allergy", "").strip().casefold(),
        cuisine=d.get("cuisine", "")[:60],
        minute=int(d.get("minute", 0)),
    )


def compatible(c, d):
    return (
        active(c)
        and all(c[k] == d[k] for k in ["campuses", "diet", "hour"])
        and all(
            c.get(k, default) == d.get(k, default)
            for k, default in [
                ("allergy", ""),
                ("point", "Hostel gate"),
                ("quantity", 1),
                ("minute", 0),
            ]
        )
        and c["budget"] <= int(d["budget"]) <= c["budget"] * 1.25
    )


def leave(b, u, i):
    c = b.get("demand_clusters", i)
    require(u in c["members"], "Not a member")
    offers = {x["id"] for x in b.rows("restaurant_offers") if x["demand_clusters"] == i}
    require(
        not any(
            x.get("restaurant_offers") in offers
            and x["status"] not in ["Refund simulated", "Delivered"]
            for x in owned(b, "orders", u)
        ),
        "This request already has an order",
    )
    c["members"].remove(u)
    b.put("demand_clusters", **c)
    m = b.get("cluster_members", i + ":" + u)
    b.sql("delete from cluster_members where id=?", (m["id"],))
    b.put(
        "food_requests",
        **dict(b.get("food_requests", m["food_requests"]), cancelled=True),
    )
    for x in owned(b, "group_carts", u):
        if x["restaurant_offers"] in offers:
            b.sql("delete from group_carts where id=?", (x["id"],))


def aggregates(b, clusters, u):
    requests = b.rows("food_requests")
    byid = {x["id"]: x for x in requests}
    members = b.rows("cluster_members")
    for c in clusters:
        reqs = [
            byid[x["food_requests"]] for x in members if x["demand_clusters"] == c["id"]
        ]
        budgets = Counter(x["budget"] for x in reqs)
        c.update(
            count=len(reqs),
            volume=sum(x.get("quantity", 1) for x in reqs),
            budgets=dict(budgets),
            preferences=dict(
                Counter(x.get("cuisine") or x["food"] for x in reqs).most_common(3)
            ),
            status="Active" if active(c) else "Closed",
            point=c.get("point", "Hostel gate"),
        )
        c["mine"] = next((x for x in reqs if x["students"] == u), None)
    return requests


def report(reqs, orders, offers, clusters):
    valid = [x for x in orders if x["status"] not in ["Refund simulated", "Waiting"]]
    done = [
        (x["completed"] - x["placed"]) / 60
        for x in valid
        if x.get("completed") and x.get("placed")
    ]
    counts = Counter(x["students"] for x in valid)
    group = Counter(x["restaurant_offers"] for x in valid if x.get("restaurant_offers"))
    return {
        "Confirmed orders": len(valid),
        "Non-simulated GOV": "₹"
        + str(sum(x["price"] for x in valid if not x.get("sim"))),
        "Non-simulated orders": sum(not x.get("sim") for x in valid),
        "Offer conversion": f"{100*len(group)/len(offers):.1f}%" if offers else "—",
        "Repeat students": sum(n > 1 for n in counts.values()),
        "Accepted offers": f"{len(group)} / {len(offers)}",
        "Avg group size": round(sum(group.values()) / len(group), 1) if group else "—",
        "Cancelled requests": sum(bool(x.get("cancelled")) for x in reqs),
        "Expired requests": sum(len(c["members"]) for c in clusters if not active(c)),
        "Avg fulfilment": f"{sum(done)/len(done):.1f} min" if done else "—",
        "Seeded requests": sum(x["students"].startswith("seed") for x in reqs),
        "Simulated orders": sum(bool(x.get("sim")) for x in orders),
        "Student requests": sum(not x["students"].startswith("seed") for x in reqs),
    }


def insights(reqs, offers, orders):
    recent = [
        x
        for x in reqs
        if not x["students"].startswith("seed")
        and x.get("submitted", 0) > time.time() - 30 * 86400
    ]
    if len(recent) < 5 or len({int(x["submitted"] // 86400) for x in recent}) < 2:
        return "Insufficient history. Collect at least five non-seeded requests across two days."
    popular = Counter(x["food"] for x in recent).most_common(2)
    peak = Counter(x["hour"] for x in recent).most_common(1)[0][0]
    avg = sum(x["budget"] for x in recent) // len(recent)
    successful = {x["demand_clusters"] for x in offers if x["status"] == "Confirmed"}
    unfilled = Counter(
        x["food"]
        for x in recent
        if x.get("cluster") not in successful and not x.get("cancelled")
    )
    combo = Counter((x["food"], x.get("cuisine", "")) for x in recent).most_common(1)[
        0
    ][0]
    return f"Last 30 days · {len(recent)} requests. Popular meals {', '.join(f'{f} ({n})' for f,n in popular)}. Peak {peak}:00 · average budget ₹{avg}. Consider {' '.join(combo)}. Most often unmatched {next(iter(dict(unfilled.most_common(1))),'none')}. {len(successful)} clusters reached threshold across all offers. {sum(x['status']=='Cancelled' for x in offers)} offers expired or cancelled."


def address(b, u, d):
    fields = ["name", "mobile", "building", "room", "street", "city", "pin", "campuses"]
    addr = {k: d[k].strip() for k in fields}
    require(all(0 < len(v) <= 120 for v in addr.values()), "Fill in all address fields")
    require(
        re.fullmatch("[6-9][0-9]{9}", addr["mobile"])
        and re.fullmatch("[1-9][0-9]{5}", addr["pin"]),
        "Enter a 10-digit Indian mobile and 6-digit PIN",
    )
    b.get("campuses", addr["campuses"])
    if d.get("id"):
        require(b.get("addresses", d["id"])["students"] == u, "Unknown address")
    return b.put(
        "addresses",
        id=d.get("id") or secrets.token_hex(12),
        students=u,
        instructions=d.get("instructions", "")[:300],
        **addr,
    )


def catalog_item(b, row):
    m = b.get("menu_items", row["menu_items"])
    options = row.get("options", [])
    available = m.get("options", {})
    require(
        m.get("available", True) and all(x in available for x in options),
        "Item or option unavailable. Remove it from your cart.",
    )
    return dict(
        m,
        food=m["food"] + (" + " + " + ".join(options) if options else ""),
        price=m["price"] + sum(available[x] for x in options),
    )


def eligible(b, u, i):
    o = b.get("restaurant_offers", i)
    c = b.get("demand_clusters", o["demand_clusters"])
    require(
        active(c)
        and u in c["members"]
        and available(o)
        and o["expires"] > time.time()
        and len(o["buyers"]) < o.get("capacity", o["minimum"])
        and u not in o["buyers"],
        "Offer closed, expired or full",
    )
    require(
        not any(
            x["demand_clusters"] == c["id"]
            and u in x["buyers"]
            and x["status"] != "Cancelled"
            for x in b.rows("restaurant_offers")
        ),
        "Already paid for this demand",
    )
    for x in o.get("dishes", []):
        require(b.get("menu_items", x).get("available", True), "A dish is unavailable")
    return o, c


def quote(b, u, d):
    addr = b.get("addresses", d["address"])
    require(addr["students"] == u, "Unknown address")
    point = d.get("point", "Delivery")
    if d.get("id"):
        o, c = eligible(b, u, d["id"])
        require(
            any(
                x["restaurant_offers"] == o["id"] and x["status"] == "Accepted"
                for x in owned(b, "group_carts", u)
            ),
            "Accept the offer first",
        )
        point = c.get("point", "Hostel gate")
        items = [dict(food=o["food"], price=o["price"], restaurants=o["restaurants"])]
        fee = 0
    else:
        items = [
            catalog_item(b, x) for x in owned(b, "carts", u) for _ in range(x["qty"])
        ]
        fee = 15 if point == "Delivery" else 0
    require(items, "Empty cart")
    shop = b.get("restaurants", items[0]["restaurants"])
    require(
        addr["campuses"] == shop["campuses"],
        "Choose an address on the restaurant campus",
    )
    if point != "Delivery":
        b.get("pickup_points", addr["campuses"] + "/" + point)
    subtotal = sum(m["price"] for m in items)
    result = dict(
        items=items,
        restaurant=shop["id"],
        campuses=addr["campuses"],
        address=addr,
        point=point,
        subtotal=subtotal,
        fee=fee,
        price=subtotal + fee,
        food=", ".join(x["food"] for x in items),
        eta=(
            shop["minutes"]
            if not d.get("id")
            else o.get("prepTime", 20) + o.get("travel", 10)
        ),
    )
    result["revision"] = hashlib.sha256(
        json.dumps(result, sort_keys=True).encode()
    ).hexdigest()
    return result


def meals(b, d):
    out = []
    q = details(d)
    budget = int(d["budget"])
    fee = 15 if q["point"] == "Delivery" else 0
    if q["allergy"]:
        return []
    for shop in b.rows("restaurants"):
        if shop["campuses"] != d["campuses"] or time.time() + 60 * shop[
            "minutes"
        ] > deadline(d):
            continue
        items = [
            m
            for m in b.rows("menu_items")
            if m["restaurants"] == shop["id"]
            and m.get("available", True)
            and (m["diet"] == d["diet"] or m["diet"] == "Veg")
        ]
        for m in items:
            if m["diet"] != d["diet"]:
                continue
            for extra in [None] + [
                x for x in items if x["id"] != m["id"] and x["diet"] == "Veg"
            ]:
                combo = [m, extra] if extra else [m]
                total = sum(x["price"] for x in combo) * q["quantity"] + fee
                if total > budget:
                    continue
                food = " + ".join(x["food"] for x in combo)
                exact = (
                    d["food"].casefold() == m["food"].casefold()
                    and not extra
                    and m["diet"] == d["diet"]
                    and not d.get("notes")
                    and not d.get("cuisine")
                )
                out.append(
                    dict(
                        exact=exact,
                        food=food,
                        shop=shop["name"],
                        ids=[x["id"] for x in combo],
                        total=total,
                        fee=fee,
                        eta=shop["minutes"],
                        quantity=q["quantity"],
                    )
                )
    return sorted(
        out,
        key=lambda x: (
            not x["exact"],
            norm(d["food"]) not in norm(x["food"]),
            not ("drink" in d.get("notes", "").lower() and len(x["ids"]) > 1),
            x["total"],
        ),
    )[:10]


def options(text):
    result = {}
    for pair in text.split(","):
        if not pair.strip():
            continue
        k, v = pair.split("=")
        require(0 < int(v) < 5000 and len(k.strip()) > 0, "Use option=price")
        result[k.strip()] = int(v)
    return result
