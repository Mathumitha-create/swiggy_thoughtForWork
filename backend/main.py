import os, json, re, time, secrets, sqlite3, asyncio, httpx, psycopg
from contextlib import contextmanager, asynccontextmanager
from dotenv import load_dotenv
from fastapi import Response, FastAPI, HTTPException, Header, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from schema import schema, links
import food_images
import adapter, market, hashlib, math

load_dotenv()
env = os.getenv
pg = env("DATABASE_URL")
demo = env("DEMO", "true") == "true"
sb = env("SUPABASE_URL")
if not demo and not (pg and sb and env("SUPABASE_ANON_KEY")):
    raise RuntimeError("Configure Supabase before disabling demo mode")


@asynccontextmanager
async def lifespan(app):
    await start_expiry()
    images = (
        asyncio.create_task(food_images.worker(db, event))
        if food_images.enabled()
        else None
    )
    try:
        yield
    finally:
        app.state.expiry.cancel()
        if images:
            images.cancel()


app = FastAPI(title="ReverseMenu", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3002",
        "http://127.0.0.1:3002",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://swiggy-thought-for-work.vercel.app",
        "https://swiggy-thought-for-work-mwy9.vercel.app",
    ] + [
        origin.strip().rstrip("/")
        for origin in env("CORS_ORIGINS", "").split(",")
        if origin.strip()
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)
sessions = {}
roles = ["student", "restaurant", "delivery", "admin"]
uid = lambda: secrets.token_hex(12)


def check(x, msg="Invalid action", code=400):
    if not x:
        raise HTTPException(code, msg)


class DB:
    def sql(self, s, v=()):
        return self.c.execute(s.replace("?", "%s") if pg else s, v)

    def rows(self, t):
        return [
            json.loads(d) if isinstance(d, str) else d
            for d, in self.sql("select data from " + t + " order by created_at,id")
        ]

    def get(self, t, i):
        row = self.sql("select data from " + t + " where id=?", (i,)).fetchone()
        check(row, "Record unavailable", 404)
        return json.loads(row[0]) if isinstance(row[0], str) else row[0]

    def put(self, t, **d):
        d.setdefault("id", uid())
        refs = links[t].split()
        cols = ["data"] + [r + "_id" for r in refs]
        self.sql(
            f"insert into {t}(id,{','.join(cols)}) values ({','.join('?' for _ in range(len(cols)+1))}) on conflict(id) do update set "
            + ",".join(k + "=excluded." + k for k in cols),
            [d["id"], json.dumps(d)] + [d.get(r) for r in refs],
        )
        if t == "orders":
            previous = self.sql(
                "select data from order_status_history where orders_id=? order by created_at desc",
                (d["id"],),
            ).fetchall()
            if not any(
                (json.loads(x) if isinstance(x, str) else x)["status"] == d["status"]
                for x, in previous
            ):
                market.record(self, d)
        return d


@contextmanager
def db():
    b = DB()
    b.c = psycopg.connect(pg) if pg else sqlite3.connect("menu.db")
    try:
        if pg:
            b.sql("select pg_advisory_xact_lock(73311)")
        else:
            b.sql("pragma foreign_keys=on")
            b.sql("begin immediate")
        yield b
        b.c.commit()
    finally:
        b.c.close()


def join(b, c, u, req):
    i = c["id"] + ":" + u
    check(u not in c["members"], "Already joined")
    request = b.put(
        "food_requests", students=u, submitted=time.time(), cluster=c["id"], **req
    )
    if not u.startswith("seed"):
        market.notify(
            b,
            u,
            ("Demand matched · " if c["members"] else "Demand submitted · ")
            + c["food"],
        )
    b.put(
        "cluster_members",
        id=i,
        students=u,
        demand_clusters=c["id"],
        food_requests=request["id"],
    )
    c["members"].append(u)
    b.put("demand_clusters", **c)


def add_sides(b):
    existing = {x["id"] for x in b.rows("menu_items")}
    for shop in b.rows("restaurants"):
        i = "side-" + shop["id"]
        if shop["id"] in list("01234") and i not in existing:
            b.put(
                "menu_items",
                id=i,
                restaurants=shop["id"],
                food="Fresh lime soda",
                price=20,
                diet="Veg",
                cuisine="Drinks",
                options={},
            )


def seed(b):
    for campus in ["SECE Campus", "North Campus"]:
        b.put("campuses", id=campus)
    market.points(b)
    if not demo:
        return
    for r in roles:
        b.put("users", id=r, role=r)
    campus = "SECE Campus"
    b.put("students", id="student", users="student", campuses=campus)
    for j, (name, food, price, diet) in enumerate(
        [
            ("Biryani Junction", "Chicken Biryani", 139, "Non-veg"),
            ("The Pizza Project", "Margherita Pizza", 129, "Veg"),
            ("Burger District", "Chicken Burger", 99, "Non-veg"),
            ("Spice Route", "Paneer Masala", 109, "Veg"),
            ("Wok & Roll", "Fried Rice", 89, "Veg"),
        ]
    ):
        b.put(
            "restaurants",
            id=str(j),
            name=name,
            campuses=campus,
            users="restaurant" if not j else None,
            minutes=20 + 5 * j,
            rating=4.6 - j * 0.1,
        )
        b.put(
            "menu_items",
            id=str(j),
            restaurants=str(j),
            food=food,
            options={"Large": 25, "Lime soda": 20},
            extras="Large=25,Lime soda=20",
            cuisine=["Indian", "Italian", "American", "Indian", "Chinese"][j],
            price=price,
            diet=diet,
        )
    add_sides(b)
    for j, (food, n, budget, diet, hour) in enumerate(
        [
            ("Chicken Rice", 41, 100, "Non-veg", 19),
            ("Vegetarian Meals", 27, 90, "Veg", 13),
            ("High Protein Meals", 19, 150, "Non-veg", 20),
            ("Evening Snacks", 35, 60, "Veg", 17),
        ]
    ):
        req = dict(
            food=food, diet=diet, budget=budget, campuses=campus, hour=hour, notes=""
        )
        c = b.put(
            "demand_clusters",
            id=str(j),
            members=[],
            expires=time.time() + 86400,
            **req,
        )
        for k in range(n):
            u = f"seed{j}-{k}"
            b.put("users", id=u, role="student")
            b.put("students", id=u, users=u, campuses=campus)
            join(b, c, u, req)


with db() as b:
    if not pg:
        for s in schema(False):
            b.sql(s)
    if not b.rows("campuses"):
        seed(b)
    if not b.rows("pickup_points"):
        market.points(b)
    if demo:
        check(
            any(x["id"] == "admin" for x in b.rows("users")),
            "Use a dedicated demo database",
        )
        add_sides(b)
        for m in b.rows("menu_items"):
            if m["id"] in list("01234") and "options" not in m:
                m.update(
                    options={"Large": 25, "Lime soda": 20},
                    extras="Large=25,Lime soda=20",
                    cuisine=["Indian", "Italian", "American", "Indian", "Chinese"][
                        int(m["id"])
                    ],
                )
                b.put("menu_items", **m)
    for cluster in b.rows("demand_clusters"):
        if "expires" not in cluster:
            cluster["expires"] = time.time() + 86400
            b.put("demand_clusters", **cluster)
    if not demo:
        check(
            not any(x["id"] == "admin" for x in b.rows("users")),
            "Use a separate live database",
        )


@app.post("/register")
def register(data: dict):
    email = data["email"].strip().lower()
    password = data["password"]
    check(
        re.fullmatch(r"[^@ ]+@[^@ ]+\.[^@ ]+", email) and 8 <= len(password) <= 128,
        "Enter an email and at least 8 password characters",
    )
    if not demo:
        res = httpx.post(
            sb + "/auth/v1/signup",
            headers={"apikey": env("SUPABASE_ANON_KEY")},
            json=dict(email=email, password=password),
        )
        check(res.is_success, "Registration failed")
        return dict(
            message="Check your email to confirm your account before signing in."
        )
    import bcrypt

    check(len(password.encode()) <= 72, "Password is too long")
    with db() as b:
        check(
            not email.endswith("@demo.local")
            and not any(x.get("email") == email for x in b.rows("users")),
            "Email unavailable",
        )
        u = uid()
        b.put(
            "users",
            id=u,
            role="student",
            email=email,
            password=bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode(),
        )
        b.put("students", id=u, users=u, campuses="SECE Campus")
        b.put("profiles", id=u, users=u, email=email)
        event(b)
    return dict(message="Account created. Sign in now.")


@app.post("/login/{role}")
def login(role: str, data: dict):
    check(role in roles)
    if demo:
        u = role
        if role == "restaurant" and data.get("email") in [
            f"restaurant{n}@demo.local" for n in range(2, 6)
        ]:
            check(data.get("password") == "Campus123", "Incorrect credentials", 401)
            u = data["email"].split("@")[0]
            with db() as b:
                b.put("users", id=u, role="restaurant")
                shop = b.get("restaurants", str(int(u[-1]) - 1))
                update(b, "restaurants", shop, users=u)
        elif role == "student" and data.get("email") != "student@demo.local":
            import bcrypt

            with db() as b:
                profile = next(
                    (
                        x
                        for x in b.rows("users")
                        if x.get("email") == data.get("email", "").strip().lower()
                    ),
                    None,
                )
            check(
                profile
                and len(data["password"].encode()) <= 72
                and bcrypt.checkpw(
                    data["password"].encode(), profile["password"].encode()
                ),
                "Incorrect credentials",
                401,
            )
            u = profile["id"]
        else:
            check(
                data.get("email") == role + "@demo.local"
                and data.get("password") == "Campus123",
                "Incorrect credentials",
                401,
            )
        token = uid()
        sessions[token] = (u, role, time.time() + 86400)
    else:
        res = httpx.post(
            sb + "/auth/v1/token?grant_type=password",
            headers={"apikey": env("SUPABASE_ANON_KEY")},
            json=data,
        )
        check(res.is_success, "Login failed", 401)
        auth = res.json()
        u = auth["user"]
        check(u["app_metadata"].get("role", "student") == role, "Wrong workspace", 403)
        token = auth["access_token"]
        sessions[token] = (u["id"], role, time.time() + auth["expires_in"])
        with db() as b:
            b.put("users", id=u["id"], role=role)
            existing = next(
                (x for x in b.rows("profiles") if x["users"] == u["id"]), {}
            )
            b.put(
                "profiles",
                **dict(existing, id=u["id"], users=u["id"], email=u["email"]),
            )
            if role == "restaurant" and not any(
                x.get("users") == u["id"] for x in b.rows("restaurants")
            ):
                b.put(
                    "restaurants",
                    name=u["app_metadata"].get("restaurant_name", "Campus Kitchen"),
                    campuses="SECE Campus",
                    users=u["id"],
                    minutes=25,
                    rating=0,
                )
            if role == "student":
                b.put("students", id=u["id"], users=u["id"], campuses="SECE Campus")
    return dict(
        token=token,
        role=role,
        url=sb if not demo else None,
        anon=env("SUPABASE_ANON_KEY") if not demo else None,
    )


def user(token):
    s = sessions.get(token)
    check(s and s[2] > time.time(), "Sign in again", 401)
    return s[:2]


@app.post("/logout")
async def logout(authorization: str = Header()):
    sessions.pop(authorization, None)
    await adapter.forget(authorization)
    return {"signedOut": True}


@app.websocket("/ws")
async def sync(ws: WebSocket):
    await ws.accept()
    token = await ws.receive_text()
    last = None
    try:
        while True:
            user(token)
            with db() as b:
                n = b.sql("select count(*) from events").fetchone()[0]
            if n != last:
                await ws.send_text("sync")
            last = n
            try:
                await asyncio.wait_for(ws.receive_text(), timeout=1)
            except asyncio.TimeoutError:
                pass
    except Exception:
        return


EMBED_MODEL = "gemini-embedding-2"


def gemini(model, method, **payload):
    try:
        response = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:{method}",
            headers={"x-goog-api-key": env("GEMINI_API_KEY")},
            json=payload,
            timeout=20,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            503, "Gemini unavailable. Check the API key, model and quota."
        ) from None


def vector(food):
    result = gemini(
        EMBED_MODEL,
        "embedContent",
        content={"parts": [{"text": food}]},
        outputDimensionality=1536,
    )
    values = result.get("embedding", {}).get("values", [])
    check(len(values) == 1536, "Invalid Gemini embedding", 502)
    return json.dumps(values)


def parse(text):
    if env("GEMINI_API_KEY"):
        fields = {
            "food": {"type": "STRING"},
            "diet": {"type": "STRING", "enum": ["Veg", "Non-veg"]},
            "budget": {"type": "INTEGER"},
            "hour": {"type": "INTEGER"},
            "notes": {"type": "STRING"},
            "cuisine": {"type": "STRING"},
            "ingredients": {
                "type": "STRING",
                "description": "Only explicitly named core ingredients, never personal details or instructions.",
            },
            "allergy": {"type": "STRING"},
            "quantity": {"type": "INTEGER"},
            "minute": {"type": "INTEGER"},
            "point": {
                "type": "STRING",
                "enum": ["Delivery", "Hostel gate", "Cafeteria entrance", "Main gate"],
            },
        }
        result = gemini(
            env("GEMINI_MODEL") or "gemini-3.5-flash",
            "generateContent",
            systemInstruction={
                "parts": [
                    {
                        "text": "Extract a campus food request. Use a short dish name without sides for food, extras in notes, INR budget default 100, 24-hour delivery hour default 19. Classify eggs and meat as Non-veg. Extract every allergy and dietary restriction verbatim into allergy. Quantity default 1, minute 0, point Hostel gate, optional strings empty. Never invent prices or availability."
                    }
                ]
            },
            contents=[{"role": "user", "parts": [{"text": text}]}],
            generationConfig={
                "responseMimeType": "application/json",
                "responseSchema": {
                    "type": "OBJECT",
                    "properties": fields,
                    "required": list(fields),
                },
            },
        )
        try:
            parsed = json.loads(result["candidates"][0]["content"]["parts"][0]["text"])
            return {k: parsed[k] for k in fields if k in parsed}
        except (KeyError, IndexError, TypeError, ValueError):
            raise HTTPException(
                502, "Gemini could not parse this craving. Try rephrasing it."
            ) from None
    t = text.lower()
    m = re.search(r"(?:under|below|₹|rs\.?|budget|for)\s*(\d+)", t)
    h = re.search(r"(\d{1,2})\s*(am|pm)", t)
    food = re.split(
        r" with | under | before | by | below | for | ₹",
        re.sub("^(i want |i need |please )", "", t),
    )[0].strip()
    quantity = re.search(r"\b([1-9]\d?)\s+(?:plates?|portions?|servings?)", t)
    allergy = re.search(r"(?:allergic to|allergy|without|no )\s*([^,.]+)", t)
    clock = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)", t)
    return dict(
        quantity=int(quantity[1]) if quantity else 1,
        cuisine=next(
            (x for x in ["chinese", "indian", "italian", "thai"] if x in t), ""
        ),
        allergy=allergy[1] if allergy else "",
        point=(
            "Delivery"
            if "deliver" in t
            else (
                "Cafeteria entrance"
                if "cafeteria" in t
                else "Main gate" if "main gate" in t else "Hostel gate"
            )
        ),
        minute=int(clock[2]) if clock else 0,
        food=food.title(),
        diet=(
            "Non-veg"
            if re.search(r"\b(chicken|eggs?|meat|fish|non.?veg|mutton)\b", t)
            else "Veg"
        ),
        budget=int(m[1]) if m else 100,
        hour=(
            int(clock[1]) % 12 + 12 * (clock[3] == "pm")
            if clock
            else int(h[1]) % 12 + 12 * (h[2] == "pm") if h else 19
        ),
        notes=t.split(" with ", 1)[1].split(" under ")[0] if " with " in t else "",
    )


def advice(prompt, choices):
    if not choices or not env("GEMINI_API_KEY"):
        return 0, ""
    out = gemini(
        env("GEMINI_MODEL") or "gemini-3.5-flash",
        "generateContent",
        contents=[
            dict(
                parts=[
                    dict(
                        text=prompt
                        + " Select one supplied zero-based index. Give a one sentence explanation. Do not invent price, availability or discounts. "
                        + json.dumps(choices)
                    )
                ]
            )
        ],
        generationConfig=dict(
            responseMimeType="application/json",
            responseSchema=dict(
                type="OBJECT",
                properties=dict(index=dict(type="INTEGER"), reason=dict(type="STRING")),
                required=["index", "reason"],
            ),
        ),
    )
    data = json.loads(out["candidates"][0]["content"]["parts"][0]["text"])
    check(data["index"] in range(len(choices)), "Invalid proposal")
    return data["index"], data["reason"]


def suggest(c, menu, floor, n, costs):
    check(floor <= c["budget"], "Cost and margin exceed this group's budget")
    options = [
        dict(food=m["food"], dishes=[m["id"]]) for m in menu if m["diet"] == c["diet"]
    ]
    options += [
        dict(food=x["food"] + " + " + y["food"], dishes=[x["id"], y["id"]])
        for x in menu
        for y in menu
        if x["id"] != y["id"] and x["diet"] == c["diet"] and y["diet"] == "Veg"
    ]
    check(options, "Add compatible dishes to your menu first")
    options.sort(key=lambda x: market.norm(x["food"]) != market.norm(c["food"]))
    proposals = [
        dict(**x, price=p)
        for x in options[:15]
        for p in sorted(set([floor, c["budget"]]))
    ]
    idx, reason = advice(
        f"Recommend a meal for {c['food']} for {n} orders. Unit costs {costs}, floor INR {floor}.",
        proposals,
    )
    chosen = proposals[idx]
    return dict(
        **chosen,
        reason=(reason or "Lowest sustainable price.")
        + f" At {n} orders, estimated contribution ₹{n*(chosen['price']-sum(costs))}. Review before publishing.",
    )


def event(b):
    b.put("events")


def update(b, t, o, **fields):
    o.update(fields)
    return b.put(t, **o)


def expire(b):
    for c in b.rows("demand_clusters"):
        if not c.get("archived") and c.get("expires", math.inf) <= time.time():
            update(b, "demand_clusters", c, archived=True)
            for m in c["members"]:
                market.notify(b, m, "Demand closed · " + c["food"])
            event(b)
    for o in b.rows("restaurant_offers"):
        if (
            o["status"] == "Open"
            and 0 < o["expires"] - time.time() <= 120
            and not o.get("warned")
        ):
            for m in b.get("demand_clusters", o["demand_clusters"])["members"]:
                market.notify(b, m, "Offer closing soon · " + o["food"])
            update(b, "restaurant_offers", o, warned=True)
            event(b)
        if o["status"] == "Open" and o["expires"] <= time.time():
            update(b, "restaurant_offers", o, status="Cancelled")
            for order in b.rows("orders"):
                if order.get("restaurant_offers") == o["id"]:
                    update(b, "orders", order, status="Refund simulated")
                    update(
                        b,
                        "payments",
                        b.get("payments", order["payment"]),
                        status="Refund simulated",
                    )
            event(b)


@app.get("/state")
def state(authorization: str = Header()):
    u, r = user(authorization)
    with db() as b:
        expire(b)
        clusters = b.rows("demand_clusters")
        offers = b.rows("restaurant_offers")
        restaurants = b.rows("restaurants")
        own = [i["id"] for i in restaurants if i.get("users") == u]
        orders = b.rows("orders")
        requests = market.aggregates(b, clusters, u)
        stats = {}
        if r == "admin":
            valid = [
                i for i in orders if i["status"] not in ("Refund simulated", "Waiting")
            ]
            gov = sum(i["price"] for i in valid)
            n = len(valid)
            count = len(requests)
            stats = {
                "Requests": count,
                "Clusters": sum(market.active(c) for c in clusters),
                "Offers": len(offers),
                "Conversion": str(
                    round(
                        100
                        * sum(bool(i.get("restaurant_offers")) for i in valid)
                        / max(count, 1),
                        1,
                    )
                )
                + "%",
                "Orders": n,
                "GOV": f"₹{gov}",
                "AOV": f"₹{gov//max(n,1)}",
                "Contribution": f"₹{sum(i['price']-i['cost'] for i in valid if i['cost'] is not None)}",
            }
            stats.update(market.report(requests, orders, offers, clusters))
            stats["Simulated GOV"] = "₹" + str(
                sum(x["price"] for x in valid if x.get("sim"))
            )
            stats["Student conversion"] = (
                f"{100*sum(not x.get('sim') and bool(x.get('restaurant_offers')) for x in valid)/max(stats['Student requests'],1):.1f}%"
            )
            stats["Registered students"] = sum(
                not x["id"].startswith("seed") for x in b.rows("students")
            )
        for c in clusters:
            c.pop("notes", None)
            m = c.pop("members")
            c.update(count=len(m), joined=u in m)
        purchased = {
            o["demand_clusters"]
            for o in offers
            if u in o["buyers"] and o["status"] != "Cancelled"
        }
        for offer in offers:
            offer["available"] = (
                market.available(offer) and offer["demand_clusters"] not in purchased
            )
            buyers = offer.pop("buyers")
            offer["confirmed"] = len(buyers)
            offer["simulated"] = sum(x.startswith("seed") for x in buyers)
            if offer["restaurants"] not in own:
                for k in ("cost", "costs", "margin"):
                    offer.pop(k, None)
        visible = []
        for i in orders:
            if (
                (r == "student" and i["students"] == u)
                or (r == "restaurant" and i["restaurants"] in own)
                or (
                    r == "delivery"
                    and i.get("delivery_batches")
                    and b.get("delivery_batches", i["delivery_batches"]).get("users")
                    == u
                )
            ):
                if r != "student":
                    i.pop("pin", None)
                if r == "delivery" and i["status"] == "Delivered":
                    i.pop("address", None)
                if r == "student":
                    payment = b.get("payments", i["payment"])
                    i["receipt"] = {
                        k: payment.get(k)
                        for k in ("method", "transaction", "subtotal", "fee", "status")
                    }
                    i["timeline"] = sorted(
                        [
                            x
                            for x in b.rows("order_status_history")
                            if x["orders"] == i["id"]
                        ],
                        key=lambda x: x["at"],
                    )
                    i.pop("cost", None)
                if (
                    r == "restaurant"
                    or i.get("point") != "Delivery"
                    and r == "delivery"
                ):
                    i.pop("address", None)
                i.pop("students", None)
                i.pop("payment", None)
                visible.append(i)
        for shop in restaurants:
            shop.pop("users", None)
            scores = [
                x["rating"]
                for x in orders
                if x["restaurants"] == shop["id"] and x.get("rating")
            ]
            if scores:
                shop["rating"] = sum(scores) / len(scores)
        profile = next((x for x in b.rows("profiles") if x["users"] == u), {})
        items = b.rows("menu_items")
        account = adapter.accounts.get(hashlib.sha256(authorization.encode()).digest())
        food_images.attach(
            b,
            items,
            clusters,
            offers,
            restaurants,
            [r for r in requests if r["students"] == u],
            visible,
            references=account.references if account else None,
        )
        return dict(
            profile=profile,
            ai=bool(env("GEMINI_API_KEY")),
            points=b.rows("pickup_points"),
            groupCart=market.owned(b, "group_carts", u),
            addresses=market.owned(b, "addresses", u),
            history=[x for x in requests if x["students"] == u],
            insights=(
                market.insights(requests, offers, orders)
                if r in ("restaurant", "admin")
                else None
            ),
            simulatedBuyers=demo and b.get("users", "admin").get("simulate", False),
            demo=demo,
            role=r,
            liveDiscovery=env("MCP_MODE") == "live",
            own=own,
            stats=stats,
            campuses=b.rows("campuses"),
            restaurants=restaurants,
            items=items,
            clusters=clusters,
            offers=offers,
            orders=visible,
            cart=[i for i in b.rows("carts") if i["students"] == u],
            notifications=[i for i in b.rows("notifications") if i["users"] == u],
        )


def pay(b, p, u, d):
    if p["status"] != "Pending":
        return {"message": "Already processed", "orderId": p.get("orders")}
    o = None
    status = "Preparing"
    if p.get("offer"):
        o = b.get("restaurant_offers", p["offer"])
        if not market.available(o) or u in o["buyers"]:
            update(b, "payments", p, status="Refund simulated")
            return dict(message="Unavailable • refund simulated")
        o["buyers"].append(u)
        b.put("offer_acceptances", students=u, restaurant_offers=o["id"])
        if demo and o["simulate"]:
            for member in b.get("demand_clusters", o["demand_clusters"])["members"]:
                if len(o["buyers"]) >= o["minimum"]:
                    break
                if member.startswith("seed") and member not in o["buyers"]:
                    o["buyers"].append(member)
                    b.put(
                        "offer_acceptances", students=member, restaurant_offers=o["id"]
                    )
                    sim = b.put(
                        "payments",
                        students=member,
                        status="Simulated",
                        price=o["price"],
                    )
                    order = b.put(
                        "orders",
                        students=member,
                        restaurants=o["restaurants"],
                        restaurant_offers=o["id"],
                        payment=sim["id"],
                        price=o["price"],
                        food=o["food"],
                        cost=o["cost"],
                        status="Waiting",
                        sim=True,
                        campuses=p["campuses"],
                    )
                    b.put("order_items", orders=order["id"], food=o["food"])
                    update(b, "payments", sim, orders=order["id"])
        if len(o["buyers"]) >= o["minimum"]:
            o["status"] = "Confirmed"
            for buyer in o["buyers"] if len(o["buyers"]) == o["minimum"] else []:
                market.notify(b, buyer, "Minimum reached · " + o["food"])
            for order in b.rows("orders"):
                if (
                    order.get("restaurant_offers") == o["id"]
                    and order["status"] == "Waiting"
                ):
                    update(b, "orders", order, status=status)
        else:
            status = "Waiting"
        b.put("restaurant_offers", **o)
    used = {x.get("pin") for x in b.rows("orders") if x["status"] != "Delivered"}
    pin = str(secrets.randbelow(900000) + 100000)
    while pin in used:
        pin = str(secrets.randbelow(900000) + 100000)
    market.notify(b, u, "Demo payment completed · " + p["transaction"])
    order = b.put(
        "orders",
        point=p["point"],
        address=p["address"],
        placed=time.time(),
        eta=p["eta"],
        students=u,
        restaurants=p["restaurant"],
        restaurant_offers=p.get("offer"),
        payment=p["id"],
        price=p["price"],
        food=p["food"],
        cost=o["cost"] if o else None,
        status=status,
        pin=pin,
        campuses=p["campuses"],
    )
    for item in p["items"]:
        b.put(
            "order_items",
            orders=order["id"],
            menu_items=item.get("id"),
            food=item["food"],
        )
    if o:
        b.sql(
            "delete from group_carts where students_id=? and restaurant_offers_id=?",
            (u, o["id"]),
        )
    else:
        b.sql(
            "delete from cart_items where carts_id in (select id from carts where students_id=?)",
            (u,),
        )
        b.sql("delete from carts where students_id=?", (u,))
    update(b, "payments", p, orders=order["id"], status="Test paid")
    return dict(message="Demo payment successful", orderId=order["id"])


@app.get("/media/{key}")
def generated_media(key: str):
    with db() as b:
        return food_images.image_bytes(b, key)


def catalog():
    with db() as b:
        shops = [dict(id=x["id"], name=x["name"]) for x in b.rows("restaurants")]
        items = b.rows("menu_items")
        food_images.attach(b, items, [], [], shops, [], [])
        return shops, items


app.include_router(adapter.router(user, sessions, catalog))


@app.get("/discover", deprecated=True)
def discovery(response: Response, authorization: str = Header()):
    user(authorization)
    response.headers["X-Data-Source"] = "local"
    return catalog()[1]


@app.post("/action/{action}")
def act(action: str, d: dict, authorization: str = Header()):
    u, r = user(authorization)
    check(
        action
        in {
            "student": [
                "parse",
                "request",
                "join",
                "cart",
                "checkout",
                "rate",
                "address",
                "deleteAddress",
                "read",
                "leave",
                "accept",
                "quote",
                "plan",
                "combo",
                "selectAddress",
                "recommend",
            ],
            "restaurant": ["publish", "menu", "ready", "expire", "suggest"],
            "delivery": ["advance"],
            "admin": ["reset", "simulate"],
        }[r],
        "Access denied",
        403,
    )
    try:
        with db() as b:
            expire(b)
            res = run(b, u, action, d)
            if action not in ("parse", "plan", "recommend", "suggest", "quote"):
                event(b)
            return res or dict(message="Saved")
    except (KeyError, TypeError, ValueError, IndexError):
        raise HTTPException(422, "Check your entries")


def run(b, u, a, d):
    i = d.get("id")
    if a == "address":
        saved = market.address(b, u, d)
        run(b, u, "selectAddress", {"id": saved["id"]})
        return dict(id=saved["id"], message="Address saved")
    if a in ["deleteAddress", "selectAddress"]:
        addr = b.get("addresses", i)
        check(addr["students"] == u)
        if a == "deleteAddress":
            b.sql("delete from addresses where id=?", (i,))
        else:
            profile = next(
                (x for x in b.rows("profiles") if x["users"] == u), dict(id=u, users=u)
            )
            update(b, "profiles", profile, address=i)
        return
    if a == "read":
        for n in b.rows("notifications"):
            if n["users"] == u and (not i or n["id"] == i):
                update(b, "notifications", n, read=True)
        return
    if a == "leave":
        return market.leave(b, u, i)
    if a == "quote":
        return market.quote(b, u, d)
    if a == "accept":
        if d["status"] == "Remove":
            b.sql(
                "delete from group_carts where students_id=? and restaurant_offers_id=?",
                (u, i),
            )
            return
        check(d["status"] in ["Interested", "Accepted"])
        o, c = market.eligible(b, u, i)
        b.put(
            "group_carts",
            id=u + ":" + i,
            students=u,
            restaurant_offers=i,
            status=d["status"],
        )
        return dict(message=d["status"] + " · no payment yet")
    if a == "recommend":
        offers = [
            o
            for o in b.rows("restaurant_offers")
            if o["demand_clusters"] == i and market.available(o)
        ]
        check(offers and u in b.get("demand_clusters", i)["members"], "No open bids")
        offers.sort(key=lambda x: (x["price"], x["minimum"] - len(x["buyers"])))
        idx, reason = advice(
            "Prefer budget fit and threshold readiness.",
            [
                dict(
                    food=o["food"],
                    price=o["price"],
                    confirmed=len(o["buyers"]),
                    minimum=o["minimum"],
                )
                for o in offers
            ],
        )
        return dict(
            id=offers[idx]["id"],
            reason=reason or "Lowest price, then closest to threshold among tied bids.",
        )
    if a == "combo":
        check(1 <= len(d["ids"]) <= 4)
        for dish in d["ids"]:
            run(b, u, "cart", dict(id=dish, qty=d["quantity"]))
        return
    if a == "reset":
        check(
            demo
            and all(
                x["id"] in roles or x["id"].startswith(("seed", "restaurant"))
                for x in b.rows("users")
            ),
            "Reset is disabled while registered accounts exist to protect their orders.",
        )
        for t in reversed(links):
            if t != "events":
                b.sql("delete from " + t)
        seed(b)
        return
    if a == "simulate":
        check(demo)
        update(b, "users", b.get("users", "admin"), simulate=d["enabled"])
    if a == "parse":
        check(2 <= len(d["text"]) <= 300)
        return parse(d["text"])
    if a in ["request", "join", "plan"]:
        if a == "request" and d.get("replace"):
            market.leave(b, u, d["replace"])
        if a == "join":
            c = b.get("demand_clusters", i)
            check(market.active(c), "Demand closed")
            req = {
                k: c[k] for k in ("food", "budget", "hour", "campuses", "diet", "notes")
            }
            req.update(market.details(c))
            req["ingredients"] = c.get("ingredients", "")
            req["notes"] = ""
        else:
            req = dict(
                **market.details(d),
                food=d["food"].strip(),
                diet=d["diet"],
                budget=int(d["budget"]),
                hour=int(d["hour"]),
                campuses=d["campuses"],
                notes=d["notes"],
                ingredients=d.get("ingredients", "")[:180],
            )
            check(
                req["diet"] in ["Veg", "Non-veg"]
                and 0 < req["budget"] <= 5000
                and 0 <= req["hour"] < 24
                and 0 <= req["minute"] < 60
                and 1 < len(req["food"]) < 90
            )
            b.get("campuses", req["campuses"])
            c = None

            semantic = pg and env("GEMINI_API_KEY")
            v = vector(req["food"]) if semantic else None
            for x in b.rows("demand_clusters"):
                if not market.compatible(x, req):
                    continue
                match = market.norm(x["food"]) == market.norm(req["food"])
                if semantic and not match:
                    if (
                        x.get("embedding_model") != EMBED_MODEL
                        or b.sql(
                            "select embedding is null from demand_clusters where id=?",
                            (x["id"],),
                        ).fetchone()[0]
                    ):
                        b.sql(
                            "update demand_clusters set embedding=?::vector where id=?",
                            (vector(x["food"]), x["id"]),
                        )
                        update(b, "demand_clusters", x, embedding_model=EMBED_MODEL)
                    match = (
                        b.sql(
                            "select embedding <=> ?::vector from demand_clusters where id=?",
                            (v, x["id"]),
                        ).fetchone()[0]
                        < 0.18
                    )
                if match:
                    c = x
                    break
            if a == "plan":
                return dict(meals=market.meals(b, req), cluster=c["id"] if c else None)
            if not c:
                c = b.put(
                    "demand_clusters",
                    members=[],
                    expires=market.deadline(req),
                    **req,
                )
                if semantic:
                    c["embedding_model"] = EMBED_MODEL
                    b.sql(
                        "update demand_clusters set embedding=?::vector where id=?",
                        (v, c["id"]),
                    )
        join(b, c, u, req)
        return dict(
            message=(
                "Matched " + c["food"] + " by dish, diet, campus, budget and hour"
                if len(c["members"]) > 1
                else "Created a new demand group"
            )
        )
    if a in ["publish", "menu", "ready", "expire", "suggest"]:
        shop = next((x for x in b.rows("restaurants") if x.get("users") == u), None)
        check(shop, "Restaurant account unlinked")
        rid = shop["id"]
    if a == "expire":
        o = b.get("restaurant_offers", i)
        check(o["restaurants"] == rid and o["status"] == "Open")
        update(b, "restaurant_offers", o, expires=0)
        expire(b)
        return
    if a in ["publish", "menu", "suggest"]:
        price = int(d["price"])
        check(0 < price <= 5000 and 1 < len(d["food"].strip()) < 100)
        if a == "menu":
            if i:
                check(b.get("menu_items", i)["restaurants"] == rid)
            check(d["diet"] in ["Veg", "Non-veg"])
            b.put(
                "menu_items",
                id=i or uid(),
                food=d["food"],
                price=price,
                diet=d["diet"],
                restaurants=rid,
                **food_images.partner_fields(d),
                options=market.options(d.get("extras", "")),
                extras=d.get("extras", ""),
                available=d.get("available", "Yes") == "Yes",
                cuisine=d.get("cuisine", ""),
            )
        else:
            c = b.get("demand_clusters", i)
            costs = [int(d[k]) for k in ("prep", "pack", "delivery")]
            minimum = int(d["minimum"])
            capacity = int(d.get("capacity", len(c["members"])))
            margin = int(d.get("margin", 0))
            check(
                market.active(c)
                and minimum <= capacity <= 5000
                and 0 <= margin < 100
                and min(costs) >= 0,
                "Check minimum, capacity and margin",
            )
            floor = max(1, math.ceil(sum(costs) * 100 / (100 - margin)))
            dishes = d.get("dishes", [])
            menu = [
                x
                for x in b.rows("menu_items")
                if x["restaurants"] == rid
                and x.get("available", True)
                and (x["diet"] == c["diet"] or x["diet"] == "Veg")
            ]
            check(
                all(any(m["id"] == x for m in menu) for x in dishes), "Dish unavailable"
            )
            if a == "suggest":
                return suggest(c, menu, floor, minimum, costs)
            check(floor <= price, "Minimum sustainable price ₹" + str(floor))
            oid = d.get("offerId") or uid()
            if d.get("offerId"):
                old = b.get("restaurant_offers", oid)
                check(
                    old["restaurants"] == rid
                    and old["demand_clusters"] == i
                    and not old["buyers"]
                    and old["status"] == "Open",
                    "Offer is locked",
                )
                b.sql("delete from offer_items where restaurant_offers_id=?", (oid,))
                b.sql("delete from group_carts where restaurant_offers_id=?", (oid,))
            prepTime, travel = int(d.get("prepTime", 20)), int(d.get("travel", 10))
            check(
                1 <= prepTime <= 240
                and 0 <= travel <= 180
                and time.time() + 60 * (prepTime + travel) < c["expires"],
                "Cannot meet the requested deadline",
            )

            check(
                price <= c["budget"]
                and min(costs) >= 0
                and 1 <= minimum <= len(c["members"])
                and 1 <= int(d["minutes"]) <= 180
                and c["campuses"] == shop["campuses"],
                "Check campus, price, costs and minimum",
            )
            b.put(
                "restaurant_offers",
                id=oid,
                **food_images.partner_fields(d),
                capacity=capacity,
                dishes=dishes,
                margin=margin,
                prepTime=prepTime,
                travel=travel,
                restaurants=rid,
                demand_clusters=i,
                food=d["food"],
                price=price,
                cost=sum(costs),
                costs=costs,
                minimum=minimum,
                expires=min(
                    c["expires"] - 60 * (prepTime + travel),
                    time.time() + 60 * int(d["minutes"]),
                ),
                buyers=[],
                status="Open",
                simulate=demo and b.get("users", "admin").get("simulate", False),
            )
            for dish in set(dishes):
                b.put("offer_items", restaurant_offers=oid, menu_items=dish)
            for m in c["members"]:
                market.notify(b, m, f"New offer • {d['food']} ₹{price}")
    if a == "cart":
        item = b.get("menu_items", i)
        cart = [x for x in b.rows("carts") if x["students"] == u]
        check(
            all(x["restaurants"] == item["restaurants"] for x in cart),
            "Finish or clear your current cart first",
        )
        qty = int(d["qty"])
        check(0 <= qty <= 50)
        row = u + ":" + i
        old = next((x for x in cart if x["id"] == row), {})
        opts = sorted(set(d.get("options", old.get("options", []))))
        if qty:
            market.catalog_item(b, dict(menu_items=i, options=opts))
        b.sql("delete from cart_items where carts_id=?", (row,))
        if qty:
            b.put(
                "carts",
                id=row,
                options=opts,
                students=u,
                menu_items=i,
                restaurants=item["restaurants"],
                qty=qty,
            )
            b.put("cart_items", carts=row, menu_items=i, qty=qty, options=opts)
        else:
            b.sql("delete from carts where id=?", (u + ":" + i,))
    if a == "checkout":
        check(isinstance(d.get("nonce"), str) and 1 <= len(d["nonce"]) <= 100)
        pid = u + ":" + d["nonce"]
        if b.sql("select id from payments where id=?", (pid,)).fetchone():
            return pay(b, b.get("payments", pid), u, d)
        quote = market.quote(b, u, d)
        check(
            quote["revision"] == d["revision"], "Cart or price changed. Review again."
        )
        check(d["method"] in ["UPI", "Card"], "Choose a demo payment method")
        p = b.put(
            "payments",
            id=pid,
            students=u,
            offer=i,
            **quote,
            status="Pending",
            method=d["method"],
            transaction="DEMO-" + uid(),
        )
        return pay(b, p, u, d)
    if a == "ready":
        order = b.get("orders", i)
        check(order["restaurants"] == rid and order["status"] == "Preparing")
        if order.get("restaurant_offers"):
            update(
                b,
                "restaurant_offers",
                b.get("restaurant_offers", order["restaurant_offers"]),
                dispatched=True,
            )
        driver = next(
            (x["id"] for x in b.rows("users") if x["role"] == "delivery"), None
        )
        check(driver, "A delivery partner must sign in first")
        batch = b.put(
            "delivery_batches", restaurants=rid, users=driver, status="Assigned"
        )
        for x in b.rows("orders"):
            if x["id"] == i or (
                order.get("restaurant_offers")
                and x.get("restaurant_offers") == order["restaurant_offers"]
                and x["status"] == "Preparing"
            ):
                update(b, "orders", x, delivery_batches=batch["id"], status="Assigned")
    if a == "advance":
        batch = b.get("delivery_batches", i)
        check(batch["users"] == u)
        status = {
            "Assigned": "Restaurant Pickup",
            "Restaurant Pickup": "In Transit",
            "In Transit": "Arrived at Campus",
            "Arrived at Campus": "Delivered",
        }[batch["status"]]
        group = [
            x
            for x in b.rows("orders")
            if x.get("delivery_batches") == i and x["status"] != "Delivered"
        ]
        if status == "Arrived at Campus":
            for x in group:
                market.notify(
                    b,
                    x["students"],
                    "Ready for collection · " + x.get("point", "Campus"),
                )
        if status == "Delivered":
            match = next(
                (x for x in group if x.get("pin") == d["pin"] and not x.get("sim")),
                None,
            )
            check(match, "Incorrect PIN")
            group = [match] + [x for x in group if x.get("sim")]
        for x in group:
            if status == "Delivered":
                b.put("pickup_verifications", orders=x["id"], users=u, at=time.time())
            update(b, "orders", x, status=status)
        if all(
            x["status"] == status
            for x in b.rows("orders")
            if x.get("delivery_batches") == i
        ):
            update(b, "delivery_batches", batch, status=status)
        b.put("delivery_status_logs", delivery_batches=i, users=u, status=status)
    if a == "rate":
        x = b.get("orders", i)
        check(
            x["students"] == u
            and x["status"] == "Delivered"
            and not x.get("rating")
            and d["rating"] in range(1, 6)
        )
        b.put("reviews", orders=i, students=u, rating=d["rating"])
        update(b, "orders", x, rating=d["rating"])


@app.get("/demo")
def mode():
    return demo


async def start_expiry():
    async def monitor():
        def sweep():
            with db() as b:
                expire(b)

        while True:
            await asyncio.sleep(3)
            adapter.prune()
            await asyncio.to_thread(sweep)

    app.state.expiry = asyncio.create_task(monitor())
