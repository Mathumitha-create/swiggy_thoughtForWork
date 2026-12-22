import base64, hashlib, os, time, unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit, parse_qs
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from mcp import types
import adapter as sw


class Integration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        sw.accounts.clear()
        sw.clients.clear()
        self.a = sw.Account(time.time() + 600)
        self.env = patch.dict(
            os.environ, SWIGGY_REDIRECT_URI="http://localhost:3001/", MCP_MODE="live"
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    async def test_pkce(self):
        with patch.object(sw, "oauth", new_callable=AsyncMock) as oauth:
            oauth.side_effect = [
                {"client_id": "abc"},
                {"access_token": "a", "refresh_token": "b", "expires_in": 300},
            ]
            url = (await sw.begin(self.a))["url"]
            q = parse_qs(urlsplit(url).query)
            state = q["state"][0]
            self.assertEqual(q["code_challenge_method"], ["S256"])
            with self.assertRaises(HTTPException):
                await sw.finish(self.a, "wrong", "x")
            with self.assertRaises(HTTPException):
                await sw.finish(sw.Account(9999999999), state, "x")
            await sw.finish(self.a, state, "x")
            verifier = oauth.call_args.args[1]["code_verifier"]
            self.assertEqual(
                q["code_challenge"][0],
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                .decode()
                .rstrip("="),
            )
            with self.assertRaises(HTTPException):
                await sw.finish(self.a, state, "x")

    async def test_rotation(self):
        self.a.access = "old"
        self.a.refresh = "one"
        with patch.object(sw, "oauth", new_callable=AsyncMock) as oauth, patch.object(
            sw, "transport", new_callable=AsyncMock
        ) as transport:
            oauth.side_effect = [
                dict(access_token="new", refresh_token=r, expires_in=300)
                for r in ["two", "three"]
            ]
            transport.side_effect = [sw.Unauthorized(), {"tools": []}]
            await sw.fetch(self.a)
            self.assertEqual(self.a.refresh, "three")
            self.assertEqual(oauth.call_args.args[1]["refresh_token"], "two")

    async def test_tools(self):
        session = AsyncMock()
        names = [*sw.READ, "place_order"]
        tools = [types.Tool(name=n, input_schema={"type": "object"}) for n in names]
        session.list_tools.side_effect = [
            types.ListToolsResult(tools=tools[:2], next_cursor="2"),
            types.ListToolsResult(tools=tools[2:]),
        ]
        result = await sw.invoke(session, None, {})
        self.assertFalse(result["tools"][-1]["enabled"])
        with self.assertRaises(HTTPException):
            await sw.invoke(session, "place_order", {})
        session.call_tool.assert_not_awaited()
        session.list_tools.side_effect = None
        session.list_tools.return_value = types.ListToolsResult(tools=tools)
        for name, data, key in [
            (
                "get_addresses",
                {
                    "addresses": [
                        dict(id="a", addressLine="Campus", phoneNumber="private")
                    ]
                },
                "addresses",
            ),
            (
                "search_restaurants",
                {"restaurants": [dict(id="s", name="Cafe")]},
                "restaurants",
            ),
            (
                "get_restaurant_menu",
                {
                    "categories": [
                        {"subcategories": [{"items": [dict(name="Dosa", price=70)]}]}
                    ]
                },
                "items",
            ),
        ]:
            session.call_tool.return_value = types.CallToolResult(
                content=[], structured_content={"data": data}
            )
            result = await sw.invoke(session, name, {})
            self.assertTrue(result[key])
            self.assertNotIn("private", str(result))

    async def test_dish_schema(self):
        session = AsyncMock()
        schema = {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "addressId": {"type": "string"},
            },
            "required": ["query", "addressId"],
            "additionalProperties": False,
        }
        session.list_tools.return_value = types.ListToolsResult(
            tools=[types.Tool(name="search_menu", input_schema=schema)]
        )
        with self.assertRaises(HTTPException):
            await sw.invoke(session, "search_menu", {"query": "Rice"})
        session.call_tool.assert_not_awaited()
        dish = dict(
            name="Rice",
            price=100,
            isVeg=True,
            inStock=1,
            variantsV2=[
                {"name": "Size", "variations": [{"name": "Large", "price": 25}]}
            ],
        )
        session.call_tool.return_value = types.CallToolResult(
            content=[], structured_content={"data": {"items": [dish]}}
        )
        data = await sw.invoke(
            session, "search_menu", dict(query="Rice", addressId="A")
        )
        self.assertEqual(data["items"][0]["variantsV2"], dish["variantsV2"])

    def test_routes(self):
        app = FastAPI()
        app.include_router(
            sw.router(
                lambda token: ("u", token),
                {"student": ("u", "student", time.time() + 500)},
                lambda: (
                    [dict(id="1", name="Cafe")],
                    [dict(restaurants="1", food="Rice")],
                ),
            )
        )
        c = TestClient(app, headers={"authorization": "student"})
        self.assertEqual(c.get("/swiggy/tools").status_code, 409)
        self.assertEqual(
            c.get("/swiggy/status", headers={"authorization": "admin"}).status_code, 403
        )
        self.assertEqual(c.get("/swiggy/tools?mock=true").json()["source"], "mock")
        os.environ["MCP_MODE"] = "mock"
        self.assertEqual(c.post("/swiggy/login", json={}).status_code, 409)
        self.assertEqual(
            c.post(
                "/swiggy/restaurants", json=dict(addressId="demo", query="Rice")
            ).json()["restaurants"][0]["name"],
            "Cafe",
        )
        self.assertEqual(
            c.post(
                "/swiggy/menu", json=dict(addressId="demo", restaurantId="1")
            ).json()["items"][0]["food"],
            "Rice",
        )
