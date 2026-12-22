"""Session-bound, read-only Swiggy Food integration."""

import asyncio, base64, hashlib, os, secrets, time
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit
import httpx
import httpx2
import jsonschema
import food_images
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field, SecretStr

BASE = "https://mcp.swiggy.com"
READ = {"search_menu", "get_addresses", "search_restaurants", "get_restaurant_menu"}


def live():
    return os.getenv("MCP_MODE", "mock") == "live"


def callback():
    url = os.getenv("SWIGGY_REDIRECT_URI") or "http://localhost:3002/"
    p = urlsplit(url)
    if (
        not p.hostname
        or p.username
        or p.password
        or p.query
        or p.fragment
        or p.path != "/"
        or not (
            p.scheme == "https" or (p.scheme == "http" and p.hostname == "localhost")
        )
    ):
        raise HTTPException(503, "Configure a trusted frontend root URL ending in /")
    return url


@dataclass(repr=False)
class Account:
    deadline: float
    references: dict = field(default_factory=dict, init=False)
    access: str = ""
    refresh: str = ""
    expires: float = 0
    pending: tuple | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def clear(self):
        self.references.clear()
        self.access = self.refresh = ""
        self.expires = 0
        self.pending = None


accounts = {}
clients = {}
registration_lock = asyncio.Lock()


def prune():
    for k, a in list(accounts.items()):
        if a.deadline <= time.time():
            a.clear()
            del accounts[k]
        elif a.pending and a.pending[0] <= time.time():
            a.pending = None


async def oauth(endpoint, payload):
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.post(BASE + "/auth/" + endpoint, json=payload)
            if response.status_code in (400, 401, 403):
                raise HTTPException(
                    409, "Swiggy authorization rejected. Connect again."
                )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            return data
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "Swiggy authorization unavailable. Try again later."
        ) from None


async def begin(a):
    redirect = callback()
    async with registration_lock:
        if redirect not in clients:
            info = await oauth(
                "register",
                dict(
                    client_name="ReverseMenu",
                    redirect_uris=[redirect],
                    grant_types=["authorization_code", "refresh_token"],
                    response_types=["code"],
                    token_endpoint_auth_method="none",
                    scope="mcp:tools",
                ),
            )
            if not info.get("client_id"):
                raise HTTPException(502, "Swiggy registration failed")
            clients[redirect] = info["client_id"]
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    state = secrets.token_urlsafe(32)
    a.pending = (time.time() + 600, state, verifier, redirect, clients[redirect])
    return {
        "url": BASE
        + "/auth/authorize?"
        + urlencode(
            dict(
                response_type="code",
                client_id=clients[redirect],
                redirect_uri=redirect,
                scope="mcp:tools",
                state=state,
                code_challenge=challenge,
                code_challenge_method="S256",
            )
        )
    }


async def exchange(a, **payload):
    try:
        token = await oauth("token", payload)
        access, refresh = token["access_token"], token["refresh_token"]
        ttl = int(token["expires_in"])
        if ttl <= 0 or not all(isinstance(v, str) and v for v in (access, refresh)):
            raise ValueError
        a.access, a.refresh, a.expires = access, refresh, time.time() + ttl
    except HTTPException as exc:
        if exc.status_code == 409:
            a.clear()
        raise
    except (KeyError, TypeError, ValueError):
        a.clear()
        raise HTTPException(502, "Invalid Swiggy token response") from None


async def finish(a, state, code):
    if (
        not a.pending
        or a.pending[0] <= time.time()
        or not secrets.compare_digest(a.pending[1].encode(), state.encode())
    ):
        raise HTTPException(400, "Invalid or expired Swiggy login. Start again.")
    _, _, verifier, redirect, client = a.pending
    a.pending = None
    await exchange(
        a,
        grant_type="authorization_code",
        client_id=client,
        code=code,
        code_verifier=verifier,
        redirect_uri=redirect,
    )


class Unauthorized(Exception):
    pass


async def invoke(session, name, args):
    if name is not None and name not in READ:
        raise HTTPException(403, "Read-only discovery")
    tools = {}
    params = None
    for _ in range(20):
        page = await session.list_tools(params=params)
        tools.update({t.name: t for t in page.tools})
        if not page.next_cursor:
            break
        params = types.PaginatedRequestParams(cursor=page.next_cursor)
    else:
        raise HTTPException(502, "Too many tool pages")
    if name is None:
        return {
            "tools": [
                {
                    "name": k,
                    "enabled": k in READ,
                    "inputSchema": t.input_schema if k in READ else None,
                }
                for k, t in tools.items()
            ]
        }
    if name not in tools:
        raise HTTPException(502, "Swiggy does not currently advertise this tool")
    schema = tools[name].input_schema

    # Reject remote references in tool definitions before schema validation.
    def safe(node):
        if isinstance(node, list):
            return all(map(safe, node))
        if not isinstance(node, dict):
            return True
        return all(
            (
                k not in ("$ref", "$dynamicRef", "$recursiveRef")
                or str(v).startswith("#")
            )
            and safe(v)
            for k, v in node.items()
        )

    if not safe(schema):
        raise HTTPException(502, "Unsupported external schema reference")
    try:
        jsonschema.validate(args, schema)
    except jsonschema.exceptions.ValidationError:
        raise HTTPException(422, "Unsupported tool arguments") from None
    result = await session.call_tool(name, args)
    envelope = result.structured_content or {}
    if (
        result.is_error
        or envelope.get("success") is False
        or not isinstance(envelope.get("data"), dict)
    ):
        raise HTTPException(502, "Swiggy could not return these listings")
    data = envelope["data"]
    if name == "search_menu":
        return dict(
            items=[
                {
                    k: x.get(k)
                    for k in (
                        "name",
                        "price",
                        "isVeg",
                        "inStock",
                        "restaurant_name",
                        "restaurant_id",
                        "menu_item_id",
                        "priceModel",
                        "variations",
                        "variantsV2",
                        "addons",
                        "hasVariants",
                        "hasAddons",
                    )
                }
                | {"image": food_images.provider(x)}
                for x in data["items"]
            ],
            nextOffset=data.get("nextOffset"),
        )
    if name == "get_addresses":
        return dict(
            addresses=[
                {"id": v["id"], "label": v["addressLine"]} for v in data["addresses"]
            ],
            hasMore=data.get("pagination", {}).get("hasMore", False),
        )
    if name == "search_restaurants":
        shops = []
        for restaurant in data["restaurants"]:
            if not restaurant.get("id"):
                continue
            cover = food_images.provider(restaurant, restaurant=True)
            if not cover["url"]:
                for dish in data.get("dishes") or []:
                    if dish.get("restaurantId") != restaurant["id"]:
                        continue
                    photo = food_images.provider(dish)
                    if photo["url"]:
                        cover = dict(
                            photo, title=dish.get("name") or restaurant["name"]
                        )
                        break
            shops.append(
                {
                    k: restaurant.get(k)
                    for k in ("id", "name", "areaName", "avgRating", "cuisines")
                }
                | dict(image=cover)
            )
        return dict(restaurants=shops, nextOffset=data.get("nextOffset"))
    items = []
    for group in data["categories"]:
        for category in group.get("subcategories") or [group]:
            for dish in category.get("items", []):
                items.append(
                    dict(
                        food=dish["name"],
                        category=category.get("title"),
                        price=dish.get("price"),
                        veg=dish.get("isVeg"),
                        image=food_images.provider(dish),
                    )
                )
    return dict(
        items=items,
        restaurantImage=food_images.provider(
            data.get("restaurant") or {}, restaurant=True
        ),
        hasMore=data.get("hasMore", False),
    )


async def transport(a, name, args):
    denied = False

    async def inspect(response):
        nonlocal denied
        if response.status_code == 401:
            denied = True

    try:
        async with asyncio.timeout(25), httpx2.AsyncClient(
            headers={"Authorization": "Bearer " + a.access},
            follow_redirects=False,
            event_hooks={"response": [inspect]},
        ) as client:
            async with streamable_http_client(BASE + "/food", http_client=client) as (
                read,
                write,
                *_,
            ):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return await invoke(session, name, args)
    except Exception:
        if denied:
            raise Unauthorized from None
        raise HTTPException(
            502, "Swiggy Food unavailable. Retry or browse simulated listings."
        ) from None


async def fetch(a, name=None, **args):
    async with a.lock:
        if not a.access:
            raise HTTPException(409, "Connect your Swiggy account first")
        for attempt in range(2):
            if attempt or a.expires <= time.time() + 60:
                await exchange(a, grant_type="refresh_token", refresh_token=a.refresh)
            try:
                result = await transport(a, name, args)
                # Per-session references only. No saved locations or user identifiers.
                for x in result.get("items", []):
                    image = x.get("image", {})
                    veg = x.get("isVeg", x.get("veg"))
                    if image.get("source") == "Swiggy" and isinstance(veg, bool):
                        key = food_images.context(
                            dict(x, diet="Veg" if veg else "Non-veg")
                        )
                        if len(a.references) >= 100:
                            a.references.pop(next(iter(a.references)))
                        a.references[key] = (time.time() + 900, image)
                return result
            except Unauthorized:
                pass
        a.clear()
        raise HTTPException(409, "Reconnect your Swiggy account")


class Callback(BaseModel):
    state: str = Field(min_length=1, max_length=256)
    code: SecretStr = Field(min_length=1, max_length=4096)


class Search(BaseModel):
    addressId: str = Field(min_length=1, max_length=256)
    query: str = Field(min_length=1, max_length=150, pattern=r"\S")
    offset: int = Field(default=0, ge=0)


class Menu(BaseModel):
    addressId: str = Field(min_length=1, max_length=256)
    restaurantId: str = Field(min_length=1, max_length=256)
    page: int = Field(default=1, ge=1)


def router(user, sessions, catalog):
    routes = APIRouter(prefix="/swiggy", tags=["Swiggy Food"])

    def account(response: Response, authorization: str = Header()):
        response.headers["Cache-Control"] = "no-store"
        if user(authorization)[1] != "student":
            raise HTTPException(403, "Student workspace only")
        k = hashlib.sha256(authorization.encode()).digest()
        return accounts.setdefault(k, Account(sessions[authorization][2]))

    def enabled(a=Depends(account)):
        if not live():
            raise HTTPException(409, "Swiggy live mode disabled")
        return a

    @routes.get("/status")
    async def status(a=Depends(account)):
        return dict(
            mode="live" if live() else "mock", connected=live() and bool(a.access)
        )

    @routes.post("/login")
    async def login(a=Depends(enabled)):
        async with a.lock:
            return await begin(a)

    @routes.post("/callback")
    async def complete(body: Callback, a=Depends(enabled)):
        async with a.lock:
            await finish(a, body.state, body.code.get_secret_value())
        return {"connected": True}

    @routes.post("/disconnect")
    async def disconnect(a=Depends(account)):
        async with a.lock:
            a.clear()
        return {"connected": False}

    @routes.post("/dishes")
    async def dishes(body: Search, a=Depends(enabled)):
        return dict(source="live", **await fetch(a, "search_menu", **body.model_dump()))

    @routes.get("/tools")
    async def tools(mock: bool = False, a=Depends(account)):
        if mock or not live():
            return dict(
                source="mock", tools=[dict(name=n, enabled=True) for n in sorted(READ)]
            )
        return dict(source="live", **await fetch(a))

    @routes.get("/addresses")
    async def addresses(page: int = 1, mock: bool = False, a=Depends(account)):
        if mock or not live():
            return dict(
                source="mock",
                addresses=[dict(id="demo", label="SECE Campus (simulated)")],
            )
        return dict(source="live", **await fetch(a, "get_addresses", page=max(1, page)))

    @routes.post("/restaurants")
    async def restaurants(body: Search, mock: bool = False, a=Depends(account)):
        if mock or not live():
            shops, items = catalog()
            return dict(
                source="mock",
                restaurants=[
                    x
                    for x in shops
                    if body.query.lower()
                    in (
                        x["name"]
                        + " "
                        + " ".join(
                            m["food"] for m in items if m["restaurants"] == x["id"]
                        )
                    ).lower()
                ],
            )
        return dict(
            source="live", **await fetch(a, "search_restaurants", **body.model_dump())
        )

    @routes.post("/menu")
    async def menu(body: Menu, mock: bool = False, a=Depends(account)):
        if mock or not live():
            return dict(
                source="mock",
                items=[
                    m for m in catalog()[1] if m["restaurants"] == body.restaurantId
                ],
            )
        return dict(
            source="live", **await fetch(a, "get_restaurant_menu", **body.model_dump())
        )

    return routes


async def forget(token):
    account = accounts.pop(hashlib.sha256(token.encode()).digest(), None)
    if account:
        async with account.lock:
            account.clear()
