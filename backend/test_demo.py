import os, tempfile, unittest
from fastapi.testclient import TestClient


class Demo(unittest.TestCase):
    def test_loop(self):
        with tempfile.TemporaryDirectory() as folder:
            cwd = os.getcwd()
            os.chdir(folder)
            os.environ.update(
                DEMO="true", DATABASE_URL="", GEMINI_API_KEY="", RAZORPAY_KEY_ID=""
            )
            from main import app, roles

            from unittest.mock import patch
            from main import parse, vector
            import json

            sample = dict(
                food="Chicken Rice", diet="Non-veg", budget=100, hour=19, notes=""
            )
            with patch.dict(os.environ, GEMINI_API_KEY="mock"), patch(
                "main.httpx.post"
            ) as post:
                post.return_value.json.return_value = {
                    "candidates": [
                        {"content": {"parts": [{"text": json.dumps(sample)}]}}
                    ]
                }
                assert parse("chicken rice") == sample
                assert post.call_args.args[0].endswith(":generateContent")
                post.return_value.json.return_value = {
                    "embedding": {"values": [0.1] * 1536}
                }
                assert len(json.loads(vector("Chicken Rice"))) == 1536
                assert post.call_args.args[0].endswith(":embedContent")
            client = TestClient(app)
            auth = {
                r: {
                    "authorization": client.post(
                        "/login/" + r,
                        json=dict(email=r + "@demo.local", password="Campus123"),
                    ).json()["token"]
                }
                for r in roles
            }

            def state(r="student"):
                return client.get("/state", headers=auth[r]).json()

            def act(a, r="student", **d):
                res = client.post("/action/" + a, json=d, headers=auth[r])
                assert res.status_code == 200, res.text
                return res.json()

            act(
                "address",
                name="A Student",
                mobile="9876543210",
                building="A",
                room="23",
                street="Campus Road",
                city="Chennai",
                campuses="SECE Campus",
                pin="600001",
            )
            act("simulate", "admin", enabled=True)

            def review(i=None):
                if i:
                    act("accept", id=i, status="Accepted")
                data = dict(id=i, address=state()["addresses"][0]["id"], method="UPI")
                return dict(**data, revision=act("quote", **data)["revision"])

            req = act(
                "parse", text="I want chicken rice with gravy under ₹100 before 7 PM."
            )
            act("request", **req, campuses="SECE Campus")
            assert state("restaurant")["clusters"][0]["count"] == 42
            act(
                "publish",
                "restaurant",
                id="0",
                food="Chicken Rice + Gravy",
                price=99,
                prep=40,
                pack=8,
                delivery=15,
                minutes=15,
                minimum=20,
            )
            checkout = review(state()["offers"][0]["id"])
            for _ in range(2):
                act("checkout", **checkout, nonce="same")
            assert state()["offers"][0]["confirmed"] == 20
            assert state("admin")["stats"]["GOV"] == "₹1980"
            order = state()["orders"][0]
            act("ready", "restaurant", id=order["id"])
            for _ in range(4):
                act(
                    "advance",
                    "delivery",
                    id=state("delivery")["orders"][0]["delivery_batches"],
                    pin=order["pin"],
                )
            assert state()["orders"][0]["status"] == "Delivered"
            act("rate", id=order["id"], rating=5)
            act("cart", id="1", qty=2)
            act("checkout", **review(), nonce="regular")
            assert len(state()["orders"]) == 2
            act("reset", "admin")
            assert state()["clusters"][0]["count"] == 41 and not state()["orders"]
            assert (
                client.post(
                    "/action/reset", headers=auth["student"], json={}
                ).status_code
                == 403
            )
            act("request", **dict(req, diet="Veg"), campuses="SECE Campus")
            assert state()["clusters"][0]["count"] == 41
            act("join", id="0")
            act("simulate", "admin", enabled=False)
            act(
                "publish",
                "restaurant",
                id="0",
                food="Chicken Rice",
                price=99,
                prep=40,
                pack=8,
                delivery=15,
                minutes=1,
                minimum=20,
            )
            act(
                "address",
                name="A Student",
                mobile="9876543210",
                building="A",
                room="23",
                street="Campus Road",
                city="Chennai",
                campuses="SECE Campus",
                pin="600001",
            )
            act("checkout", **review(state()["offers"][0]["id"]), nonce="pending")
            assert state()["orders"][0]["status"] == "Waiting"
            from main import db, update

            with db() as b:
                update(
                    b, "restaurant_offers", b.rows("restaurant_offers")[0], expires=0
                )
            assert state()["orders"][0]["status"] == "Refund simulated"
            os.chdir(cwd)
