"""Offline lifecycle including two independent buyers and a partner."""

import os, tempfile, unittest, asyncio
from unittest.mock import patch
from fastapi.testclient import TestClient
from concurrent.futures import ThreadPoolExecutor


class Marketplace(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.temp.name)
        config = patch.dict(
            os.environ, DEMO="true", DATABASE_URL="", GEMINI_API_KEY="", MCP_MODE="mock"
        )
        config.start()
        self.addCleanup(config.stop)
        import main

        self.main = main
        with main.db() as b:
            for stmt in main.schema(False):
                b.sql(stmt)
            main.seed(b)
        self.client = TestClient(main.app)
        self.login = {}
        for role in main.roles:
            self.sign(role, role, role + "@demo.local")

    def sign(self, user, role, email):
        r = self.client.post(
            "/login/" + role, json=dict(email=email, password="Campus123")
        )
        self.assertEqual(r.status_code, 200)
        self.login[user] = {"authorization": r.json()["token"]}

    def state(self, user="student"):
        return self.client.get("/state", headers=self.login[user]).json()

    def action(self, action, user="student", code=200, **data):
        r = self.client.post("/action/" + action, headers=self.login[user], json=data)
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def address(self, user="student"):
        return self.action(
            "address",
            user,
            name="Student",
            mobile="9876543210",
            building="Block A",
            room="245",
            street="College Road",
            city="Chennai",
            pin="600001",
            campuses="SECE Campus",
        )["id"]

    def test_competition(self):
        email = "test@example.test"
        self.assertEqual(
            self.client.post(
                "/register", json=dict(email=email, password="Campus123")
            ).status_code,
            200,
        )
        self.sign("second", "student", email)
        self.sign("shop2", "restaurant", "restaurant2@demo.local")
        addr = self.address()
        addr2 = self.address("second")
        self.action("deleteAddress", "second", code=400, id=addr)
        self.assertEqual(len(self.state("restaurant")["addresses"]), 0)
        with self.client.websocket_connect("/ws") as ws:
            ws.send_text(self.login["restaurant"]["authorization"])
            self.assertEqual(ws.receive_text(), "sync")
            self.action("join", id="0")
            self.assertEqual(ws.receive_text(), "sync")
        self.action("join", "second", id="0")
        self.action("join", id="0", code=400)
        self.assertEqual(self.state("restaurant")["clusters"][0]["count"], 43)
        payload = dict(
            id="0",
            food="Rice bowl",
            price=95,
            prep=40,
            pack=5,
            delivery=10,
            margin=10,
            minutes=30,
            capacity=1,
            minimum=1,
        )
        self.action("publish", "restaurant", **payload)
        self.action("publish", "shop2", **dict(payload, price=98))
        offers = self.state()["offers"]
        self.assertEqual(len(offers), 2)
        self.assertNotIn("costs", offers[0])
        oid = offers[0]["id"]
        self.assertTrue(
            any("New offer" in n["text"] for n in self.state()["notifications"])
        )
        self.action("read")
        self.assertTrue(all(x["read"] for x in self.state()["notifications"]))
        requests = []
        for user, location in [("student", addr), ("second", addr2)]:
            self.action("accept", user, id=oid, status="Accepted")
            self.assertFalse(self.state(user)["orders"])
            q = self.action("quote", user, id=oid, address=location)
            requests.append(
                (
                    user,
                    dict(
                        address=location,
                        id=oid,
                        revision=q["revision"],
                        method="Card",
                        nonce="pay1",
                    ),
                )
            )

        def submit(req):
            user, data = req
            return self.client.post(
                "/action/checkout", headers=self.login[user], json=data
            )

        with ThreadPoolExecutor(2) as pool:
            res = list(pool.map(submit, requests))
        self.assertEqual(sorted(r.status_code for r in res), [200, 400])
        winner = next(n for n, r in enumerate(res) if r.status_code == 200)
        self.assertEqual(
            submit(requests[winner]).json()["orderId"], res[winner].json()["orderId"]
        )
        self.assertEqual(self.state("admin")["stats"]["Confirmed orders"], 1)
        order = self.state(requests[winner][0])["orders"][0]
        shop = "restaurant" if order["restaurants"] == "0" else "shop2"
        self.assertNotIn("address", self.state(shop)["orders"][0])
        self.action("ready", shop, id=order["id"])
        batch = self.state("delivery")["orders"][0]["delivery_batches"]
        for _ in range(3):
            self.action("advance", "delivery", id=batch)
        self.action("advance", "delivery", id=batch, pin="000000", code=400)
        self.action("advance", "delivery", id=batch, pin=order["pin"])
        self.action("advance", "delivery", id=batch, pin=order["pin"], code=422)
        with self.main.db() as b:
            self.assertEqual(len(b.rows("pickup_verifications")), 1)
            self.assertEqual(len(b.rows("payments")), 1)
        self.assertEqual(
            self.state(requests[winner][0])["orders"][0]["timeline"][-1]["status"],
            "Delivered",
        )

    def test_edits(self):
        d = dict(
            food="Spicy chicken rice combo",
            campuses="SECE Campus",
            hour=19,
            budget=110,
            diet="Non-veg",
            notes="",
        )
        self.assertEqual(self.action("plan", **d)["cluster"], "0")
        self.action("request", **d)
        self.action("request", **d, replace="0", allergy="peanut")
        self.assertEqual(self.state()["clusters"][0]["count"], 41)
        self.assertIsNone(self.action("plan", **d, allergy="milk")["cluster"])
        self.assertIsNone(self.action("plan", **d, point="Delivery")["cluster"])
        self.action(
            "leave", id=next(c["id"] for c in self.state()["clusters"] if c["joined"])
        )
        self.action("cart", id="0", qty=2, options=["Large"])
        addr = self.address()
        q = self.action("quote", address=addr)
        self.assertEqual(q["price"], 343)
        self.action("cart", id="0", qty=1)
        self.action(
            "checkout",
            address=addr,
            nonce="test",
            method="Card",
            revision=q["revision"],
            code=400,
        )
        self.assertFalse(self.state()["orders"])

    def test_image_cache(self):
        import food_images

        self.action("join", id="0")
        self.action(
            "publish",
            "restaurant",
            id="0",
            food="Chicken Rice + Gravy",
            price=99,
            minimum=1,
            prep=20,
            delivery=5,
            pack=5,
            minutes=10,
            photoUrl="https://example.org/meal.webp",
        )
        student = self.state()
        photo = student["offers"][0]["image"]
        self.assertEqual(photo["url"], "https://example.org/meal.webp")
        self.assertEqual(photo["source"], "Restaurant")
        self.assertEqual(photo["fallback"], "/food/rice-gravy.webp")
        self.assertEqual(
            student["history"][0]["image"], student["clusters"][0]["image"]
        )
        self.assertTrue(
            all(
                x["image"]["url"] == "/photos/lime-soda.webp"
                for x in student["items"]
                if x["food"] == "Fresh lime soda"
            )
        )
        self.action(
            "request",
            food="Sweet potato roulade",
            diet="Veg",
            hour=17,
            campuses="SECE Campus",
            budget=110,
            notes="",
            ingredients="potato",
        )
        self.state()
        with self.main.db() as b:
            before = len(b.rows("image_cache"))
        with patch.dict(
            os.environ,
            FOOD_IMAGE_GENERATION="true",
            FOOD_COMMONS_LOOKUP="false",
            GEMINI_API_KEY="mock",
        ), patch.object(
            food_images, "generate", return_value=(b"test-photo", "image/png")
        ) as generate:
            for _ in range(2):
                asyncio.run(food_images.process_one(self.main.db, self.main.event))
            generate.assert_awaited_once()
        photo = next(
            x for x in self.state()["clusters"] if x["food"] == "Sweet potato roulade"
        )["image"]
        response = self.client.get(photo["url"])
        self.assertEqual(response.content, b"test-photo")
        self.assertIn("immutable", response.headers["cache-control"])
        with self.main.db() as b:
            self.assertEqual(len(b.rows("image_cache")), before)
