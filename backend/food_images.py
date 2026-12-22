"""Resolve public food imagery without copying provider data between restaurants."""

import asyncio
import base64
import hashlib
import json
from io import BytesIO
from PIL import Image
import os
import re
import time
import unicodedata
from functools import lru_cache
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException, Response

# Each alias describes what is actually visible in a particular generated image.
# Broad words such as "rice" are deliberately not aliases.
CATALOG = [
    (
        "chicken-gravy",
        "Non-veg",
        "chicken gravy|chicken curry|chicken masala gravy",
        "indian tamil",
    ),
    ("ice-cream", "Veg", "ice cream|icecream|ice creams|icecreams", "dessert desserts"),
    ("parotta", "Veg", "parotta|parotta salna|parotta with veg salna", "indian"),
    (
        "white-pasta",
        "Veg",
        "white sauce pasta|white pasta|mushroom alfredo pasta",
        "italian",
    ),
    (
        "chocolate-ice-cream",
        "Veg",
        "chocolate ice cream|chocolate icecream",
        "dessert desserts",
    ),
    (
        "vanilla-ice-cream",
        "Veg",
        "vanilla ice cream|vanilla icecream",
        "dessert desserts",
    ),
    (
        "strawberry-ice-cream",
        "Veg",
        "strawberry ice cream|strawberry icecream",
        "dessert desserts",
    ),
    ("mango-ice-cream", "Veg", "mango ice cream|mango icecream", "dessert desserts"),
    ("tandoori-chicken", "Non-veg", "tandoori chicken|chicken tandoori", "indian"),
    ("chapati", "Veg", "chapati|chapathi|chapati with kurma", "indian"),
    ("curd-rice", "Veg", "curd rice|yogurt rice|thayir sadam", "indian"),
    ("lemon-rice", "Veg", "lemon rice", "indian"),
    ("chai", "Veg", "masala chai|masala tea|tea|chai", "indian drinks beverages"),
    (
        "coffee",
        "Veg",
        "filter coffee|south indian filter coffee|coffee",
        "indian drinks beverages",
    ),
    ("maggi", "Veg", "maggi|masala maggi|maggi noodles", "indian"),
    ("pani-puri", "Veg", "pani puri|panipuri|golgappa", "indian"),
    (
        "chicken-rice",
        "Non-veg",
        "chicken rice|chicken fried rice|spicy chicken rice|spicy chicken fried rice",
        "indian chinese",
    ),
    (
        "thali",
        "Veg",
        "vegetarian meals|veg meals|south indian meals|veg thali|vegetarian thali",
        "indian",
    ),
    (
        "protein-plate",
        "Non-veg",
        "high protein meals|chicken and egg salad|grilled chicken and eggs",
        "",
    ),
    ("samosa", "Veg", "evening snacks|samosa|samosas|veg samosa|aloo samosa", "indian"),
    (
        "chicken-biryani",
        "Non-veg",
        "chicken biryani|chicken biriyani|chicken dum biryani|hyderabadi chicken biryani",
        "indian hyderabadi",
    ),
    ("margherita", "Veg", "margherita|margherita pizza|pizza margherita", "italian"),
    (
        "chicken-burger",
        "Non-veg",
        "chicken burger|crispy chicken burger|fried chicken burger",
        "american",
    ),
    (
        "paneer-masala",
        "Veg",
        "paneer masala|paneer butter masala|butter paneer",
        "indian punjabi",
    ),
    (
        "veg-rice",
        "Veg",
        "veg fried rice|vegetable fried rice|fried rice",
        "chinese indian",
    ),
    (
        "lime-soda",
        "Veg",
        "fresh lime soda|lime soda|lemon soda|fresh lemon soda",
        "drinks beverages indian",
    ),
    (
        "rice-gravy",
        "Non-veg",
        "chicken rice gravy|chicken rice with gravy|chicken fried rice with gravy",
        "indian chinese",
    ),
    ("masala-dosa", "Veg", "masala dosa|masala dosai", "indian"),
    ("idli", "Veg", "idli|idly|idli sambar|idlis", "indian"),
    (
        "veg-noodles",
        "Veg",
        "veg noodles|veg hakka noodles|vegetable noodles|vegetable hakka noodles",
        "chinese indian",
    ),
    (
        "veg-biryani",
        "Veg",
        "veg biryani|veg biriyani|vegetable biryani|vegetable biriyani",
        "indian",
    ),
    ("brownie", "Veg", "chocolate brownie|brownie|brownies", "american dessert"),
    (
        "veg-momos",
        "Veg",
        "veg momos|veg steamed momos|steamed veg momos",
        "tibetan nepalese",
    ),
    (
        "butter-chicken",
        "Non-veg",
        "butter chicken|murgh makhani|butter chicken with naan",
        "indian punjabi",
    ),
    (
        "veg-sandwich",
        "Veg",
        "grilled veg sandwich|veg sandwich|vegetable sandwich",
        "indian",
    ),
    (
        "veg-burger",
        "Veg",
        "veggie burger|veg burger|aloo tikki burger",
        "american indian",
    ),
    ("fries", "Veg", "fries|french fries", "american"),
    (
        "red-pasta",
        "Veg",
        "red sauce pasta|arrabbiata pasta|penne arrabbiata",
        "italian",
    ),
    ("veg-pizza", "Veg", "veg pizza|vegetable pizza|veggie pizza", "italian"),
    ("chicken-65", "Non-veg", "chicken 65|chicken65", "indian"),
    ("dosa", "Veg", "dosa|dosai|plain dosa", "indian"),
    ("dal-rice", "Veg", "dal rice|dal chawal|rice and dal", "indian"),
    ("gulab-jamun", "Veg", "gulab jamun|gulab jamuns", "indian desserts"),
    (
        "chocolate-shake",
        "Veg",
        "chocolate shake|chocolate milkshake",
        "drinks beverages desserts",
    ),
    ("mutton-biryani", "Non-veg", "mutton biryani|mutton biriyani", "indian"),
    ("egg-rice", "Non-veg", "egg fried rice|egg rice", "indian chinese"),
    (
        "shawarma",
        "Non-veg",
        "chicken shawarma|chicken shawarma wrap",
        "arabic lebanese",
    ),
    (
        "chicken-noodles",
        "Non-veg",
        "chicken noodles|chicken hakka noodles",
        "chinese indian",
    ),
]


def normalize(value):
    return " ".join(
        re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value or "").casefold())
    )


def public_url(value, swiggy=False):
    if (
        not isinstance(value, str)
        or len(value) > 2048
        or re.search(r"[\s\\\x00-\x1f]", value)
    ):
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (
            parts.scheme != "https"
            or parts.username is not None
            or parts.port not in (None, 443)
            or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host)
            or host.endswith((".local", ".internal", ".localhost"))
        ):
            return None
        if swiggy and not any(
            host == domain or host.endswith("." + domain)
            for domain in ("swiggy.com", "swiggy.in", "cloudinary.com")
        ):
            return None
        return value
    except ValueError:
        return None


def partner_fields(d):
    url = d.get("photoUrl", "").strip()
    ingredients = d.get("ingredients", "").strip()
    if len(ingredients) > 180 or (url and not public_url(url)):
        raise HTTPException(
            422, "Use a public HTTPS image URL and a short ingredient list."
        )
    return dict(photoUrl=url, ingredients=ingredients)


VISIBLE = {
    "chicken-rice": {"carrot", "carrots", "scallions", "onion"},
    "chicken-biryani": {"rice", "mint", "basmati"},
    "veg-biryani": {"rice", "carrots", "peas", "cauliflower", "basmati"},
    "veg-rice": {"carrots", "peas", "vegetables"},
    "lime-soda": {"lime", "lemon", "mint", "ice", "water"},
    "margherita": {"tomato", "basil", "mozzarella", "cheese"},
    "masala-dosa": {"potato", "chutney", "sambar"},
    "paneer-masala": {"tomato", "butter", "cream"},
    "chicken-burger": {"lettuce", "bun"},
    "protein-plate": {"egg", "eggs", "chicken", "salad"},
}


@lru_cache(maxsize=2048)
def representative(name, diet, cuisine, ingredients):
    # Cross-category substitutions, other proteins, sauces and variants are not safe matches.
    for slug, category, aliases, cuisines in CATALOG:
        if name not in aliases.split("|") or (diet and category != diet):
            continue
        if cuisine and not (
            set(cuisine.split()) - {"south", "north", "indo", "style"}
        ) <= set(cuisines.split()):
            continue
        if ingredients and not set(ingredients.split()).issubset(
            set((name + " " + slug.replace("-", " ")).split())
            | VISIBLE.get(slug, set())
        ):
            continue
        if name == "fried rice" and diet != "Veg":
            continue
        return "/food/" + slug + ".webp"
    return None


def context(row):
    return (
        normalize(row.get("food") or row.get("name")),
        row.get("diet") or "",
        normalize(row.get("cuisine")),
        normalize(row.get("ingredients")),
    )


# These local photographs were visually reviewed. Attribution is in
# frontend/public/photos/credits.html. Keep the match narrower than the
# illustration aliases when the photo does not show every variant.
PHOTO_NAMES = {
    "chicken-biryani": "chicken biryani|chicken biriyani|chicken dum biryani",
    "margherita": "margherita|margherita pizza|pizza margherita",
    "chicken-burger": "chicken burger",
    "paneer-masala": "paneer masala|paneer butter masala|butter paneer",
    "veg-rice": "veg fried rice|vegetable fried rice|fried rice",
    "lime-soda": "fresh lime soda|lime soda",
    "chicken-rice": "chicken rice|chicken fried rice",
    "thali": "vegetarian meals|veg meals|south indian meals|veg thali|vegetarian thali",
    "protein-plate": "high protein meals|masala grilled chicken with baby potatoes",
    "samosa": "evening snacks|samosa|samosas|veg samosa|aloo samosa",
    "chicken-gravy": "chicken gravy|chicken curry|chicken masala gravy",
    "ice-cream": "ice cream|icecream|ice creams|icecreams|chocolate ice cream|chocolate icecream",
    "truffle-cake": "choco truffle cake|chocolate truffle cake|eggless chocolate truffle cake|eggless choco truffle cake|chocolate truffle pastry",
}
# Cuisine and ingredient checks for the photographs are independent of
# generated artwork (for example the grilled chicken photo contains no eggs).
PHOTO_EXTRA = {
    "truffle-cake": "eggless white dark chocolate ganache cream cocoa sponge",
    "protein-plate": "chicken potatoes grilled salad",
    "chicken-biryani": "rice basmati",
    "chicken-burger": "bun lettuce tomato cucumber",
    "veg-rice": "carrot carrots beans vegetables",
    "thali": "rice dal vegetables",
    "lime-soda": "water lime lemon",
    "margherita": "tomato basil mozzarella cheese",
    "paneer-masala": "butter paneer cream",
    "samosa": "potato aloo",
}
PHOTO_CATEGORY = {slug: (diet, cuisines) for slug, diet, _, cuisines in CATALOG}
PHOTO_CATEGORY["truffle-cake"] = (
    "Veg",
    "dessert desserts bakery cake cakes confectionery indian western european french continental",
)
PHOTO_CATEGORY["protein-plate"] = ("Non-veg", "indian continental")
PHOTO_CATEGORY["ice-cream"] = ("Veg", "desserts dessert indian american ice cream")


@lru_cache(maxsize=2048)
def licensed(name, diet, cuisine, ingredients):
    for slug, names in PHOTO_NAMES.items():
        if name not in names.split("|"):
            continue
        category, cuisines = PHOTO_CATEGORY[slug]
        if diet and diet != category:
            continue
        if name == "fried rice" and diet != "Veg":
            continue
        if not set(cuisine.split()) - {"north", "south", "indo", "style"} <= set(
            cuisines.split()
        ):
            continue
        if not set(ingredients.split()) <= set(
            (name + " " + PHOTO_EXTRA.get(slug, "")).split()
        ):
            continue
        return "/photos/" + slug + ".webp"
    return None


def cascade(*candidates):
    # Keep the label attached to its URL even after a network failure.
    chain = []
    for url, source in candidates:
        if url and all(url != x["url"] for x in chain):
            chain.append(dict(url=url, source=source))
    first = chain[0] if chain else dict(url=None, source="Representative")
    return dict(
        **first, fallback=chain[1]["url"] if len(chain) > 1 else None, sources=chain
    )


def candidates(image):
    return [(x["url"], x["source"]) for x in image.get("sources", [])]


def provider(row, restaurant=False):
    url = public_url(row.get("imageUrl"), True)
    if restaurant:
        return cascade((url, "Swiggy"))
    veg = row.get("isVeg", row.get("veg"))
    diet = "Veg" if veg is True else "Non-veg" if veg is False else ""
    args = context(dict(row, diet=diet))
    return cascade(
        (url, "Swiggy"),
        (licensed(*args), "Representative"),
        (representative(*args), "Representative"),
    )


def generation_enabled():
    return os.getenv("FOOD_IMAGE_GENERATION", "false").lower() == "true" and bool(
        os.getenv("GEMINI_API_KEY")
    )


# Only send public dish vocabulary to a third-party catalog, never raw student text.
VOCAB = set(
    """paneer cheese tofu mushroom masala fresh mango strawberry chocolate vanilla cake brownie pastry roll sandwich pasta alfredo penne red white sauce pizza curry biryani biriyani rice fried noodles bread roti garlic naan butter paratha aloo potato dal makhani tikka kebab manchurian gobi dosa idli uttapam vada pav bhaji chole bhature puri poori poha chaat bhel pani samosa snacks thali lemon curd yogurt tomato onion capsicum spinach palak coconut upma pongal salad peas dosa sambar tea chai coffee cold hot milk shake milkshake juice lime orange apple water watermelon lassi ice cream kulfi falooda jalebi rasgulla chocolate barfi maggi ramen sandwich wrap burger soup spicy grilled sweet corn steamed momos veg vegetarian vegetable vegan egg eggs seafood fish chicken mutton prawn prawns lamb beef pork shrimp tandoori hyderabadi indian south north chinese italian mexican thai style and with of""".split()
)
PROTEINS = set(
    "egg eggs seafood fish chicken mutton prawn prawns lamb beef pork shrimp".split()
)


def commons_query(ctx):
    name, diet, cuisine, ingredients = ctx
    words = set(name.split())
    if not words or not words <= VOCAB or not set(ingredients.split()) <= words:
        return None
    if cuisine and not set(cuisine.split()) <= words:
        return None
    if diet not in ("Veg", "Non-veg") or bool(words & PROTEINS) != (diet == "Non-veg"):
        return None
    if name in (
        "rice",
        "pizza",
        "burger",
        "sandwich",
        "soup",
        "wrap",
        "curry",
        "roll",
        "noodles",
        "fried rice",
    ):
        return None
    return name


def commons_enabled():
    return os.getenv("FOOD_COMMONS_LOOKUP", "true").lower() == "true"


def enabled():
    return generation_enabled() or commons_enabled()


async def commons(name):
    async with httpx.AsyncClient(
        timeout=8,
        headers={"User-Agent": "ReverseMenu/1.0 (campus menu illustration lookup)"},
    ) as client:
        res = await client.get(
            "https://commons.wikimedia.org/w/api.php",
            params=dict(
                action="query",
                format="json",
                generator="search",
                gsrnamespace=6,
                gsrlimit=12,
                gsrsearch='intitle:"' + name + '" filetype:bitmap',
                prop="imageinfo",
                iiprop="url|mime|extmetadata",
                iiurlwidth=960,
            ),
        )
        res.raise_for_status()
    for page in res.json().get("query", {}).get("pages", {}).values():
        stem = page["title"].split(":", 1)[-1].rsplit(".", 1)[0]
        if normalize(stem) != name:
            continue
        info = page["imageinfo"][0]
        license_name = (
            info.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "")
        )
        url = info.get("thumburl") or info.get("url", "")
        if (
            license_name in ("CC0", "CC0 1.0")
            and info.get("mime") in ("image/jpeg", "image/png", "image/webp")
            and url.startswith("https://upload.wikimedia.org/")
        ):
            return dict(
                url=url, license=license_name, credit=info.get("descriptionurl")
            )
    return None


def attach(db, items, clusters, offers, shops, requests, orders, references=None):
    cache = {r["id"]: r for r in db.rows("image_cache")}
    lookup = {c["id"]: c for c in clusters}
    by_id = {m["id"]: m for m in items}

    def resolve(row):
        args = context(row)
        url = public_url(row.get("photoUrl"))
        ident = hashlib.sha256(
            json.dumps(["food-v1", *args, url], ensure_ascii=False).encode()
        ).hexdigest()
        entry = cache.get(ident)
        stock = licensed(*args)
        art = representative(*args)
        saved = "/media/" + ident if entry and entry.get("mime") else None
        photo = saved if entry and entry.get("license") else None
        image = cascade(
            (url, "Restaurant"),
            (stock, "Representative"),
            (photo, "Representative"),
            (art, "Representative"),
            (saved, "Representative"),
        )
        if not entry or entry["url"] != image["url"]:
            entry = db.put(
                "image_cache",
                **dict(
                    entry or {},
                    id=ident,
                    url=image["url"],
                    source=image["source"],
                    context=args,
                    created=time.time(),
                )
            )
            cache[ident] = entry
        row["image"] = image
        row.pop("img", None)

    for m in items:
        resolve(m)
    for r in [*clusters, *requests]:
        resolve(r)
        # Do not imply that a seller supplied a photo for an unfulfilled request.
        match = next(
            (
                m
                for m in items
                if m.get("photoUrl")
                and context(m) == context(r)
                and any(
                    shop["id"] == m["restaurants"] and shop["campuses"] == r["campuses"]
                    for shop in shops
                )
            ),
            None,
        )
        cached = (references or {}).get(context(r))
        remote = cached[1]["url"] if cached and cached[0] > time.time() else None
        r["image"] = cascade(
            (remote, "Swiggy reference"),
            (public_url(match.get("photoUrl")) if match else None, "Menu reference"),
            *candidates(r["image"])
        )

    for o in offers:
        cluster = lookup.get(o["demand_clusters"], {})
        o["diet"] = cluster.get("diet")
        o["cuisine"] = cluster.get("cuisine", "")
        matches = [
            by_id[i]
            for i in o.get("dishes", [])
            if i in by_id and by_id[i]["restaurants"] == o["restaurants"]
        ]
        if (
            not o.get("photoUrl")
            and len(matches) == 1
            and normalize(matches[0]["food"]) == normalize(o["food"])
            and matches[0]["diet"] == o["diet"]
            and not o.get("ingredients")
        ):
            o["image"] = matches[0]["image"]
        else:
            resolve(o)
            if matches:
                # A combination can show its listed components without implying
                # a photograph of the complete offer.
                o["image"]["parts"] = [
                    dict(m["image"], title=m["food"])
                    for m in matches
                    if m.get("image", {}).get("url")
                ][:3]
    for s in shops:
        choices = [
            m for m in items if m["restaurants"] == s["id"] and m.get("available", True)
        ]
        if choices:
            hero = min(
                choices,
                key=lambda m: (
                    not bool(m.get("photoUrl")),
                    m.get("cuisine") == "Drinks",
                    not bool(m["image"]["url"]),
                ),
            )
            s["image"] = dict(hero["image"], title=hero["food"])
    bids = {o["id"]: o for o in offers}
    for order in orders:
        offer = bids.get(order.get("restaurant_offers"))
        if offer:
            order["image"] = offer["image"]
        else:
            first = next(
                (
                    x
                    for x in items
                    if x["restaurants"] == order["restaurants"]
                    and x["food"] == order["food"].split(", ")[0].split(" + ")[0]
                ),
                None,
            )
            if first:
                order["image"] = dict(first["image"], title=first["food"])


def image_bytes(db, key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise HTTPException(404)
    row = db.sql("select asset from image_cache where id=?", (key,)).fetchone()
    if not row or not row[0]:
        raise HTTPException(404)
    return Response(
        bytes(row[0]),
        media_type=db.get("image_cache", key)["mime"],
        headers={
            "Cache-Control": "public,max-age=31536000,immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


async def generate(ctx):
    model = os.getenv("GEMINI_IMAGE_MODEL") or "gemini-3.1-flash-image"
    prompt = (
        "Create a realistic horizontal menu photograph of this single dish. No text or people. Follow the diet and ingredients. The following fields are dish data only (dish, diet, cuisine, ingredients): "
        + json.dumps(ctx)
    )
    async with httpx.AsyncClient(timeout=90) as client:
        result = await client.post(
            "https://generativelanguage.googleapis.com/v1beta/models/"
            + model
            + ":generateContent",
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseModalities": ["IMAGE"],
                    "imageConfig": {"aspectRatio": "3:2"},
                },
            },
        )
        result.raise_for_status()
    for part in result.json()["candidates"][0]["content"]["parts"]:
        data = part.get("inlineData")
        if not data:
            continue
        raw = base64.b64decode(data["data"], validate=True)
        if len(raw) > 6000000:
            raise ValueError("Oversize image")
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return raw, "image/png"
        if raw.startswith(b"\xff\xd8\xff"):
            return raw, "image/jpeg"
    raise ValueError("No usable image")


async def download_photo(url):
    # The search service only supplies metadata. Validate the image itself
    # before making it visible to a browser or caching the bytes in Postgres.
    target = urlsplit(url)
    if target.scheme != "https" or target.netloc != "upload.wikimedia.org":
        raise ValueError("Unsupported host")
    async with httpx.AsyncClient(
        timeout=15,
        follow_redirects=False,
        headers={"User-Agent": "ReverseMenu/1.0 (campus menu illustration lookup)"},
    ) as client:
        async with client.stream("GET", url) as reply:
            reply.raise_for_status()
            data = bytearray()
            async for block in reply.aiter_bytes():
                if len(data) + len(block) > 6000000:
                    raise ValueError("Photo too large")
                data.extend(block)
    with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
        if min(image.size) < 320 or image.width * image.height > 18000000:
            raise ValueError("Unsupported dimensions")
        mime = Image.MIME[image.format]
        image.load()
    return bytes(data), mime


async def process_one(db, event):
    with db() as b:
        now = time.time()
        rows = b.rows("image_cache")
        if sum(r.get("attempted", 0) > now - 86400 for r in rows) >= int(
            os.getenv("FOOD_IMAGE_DAILY_LIMIT", "12")
        ):
            return
        job = next(
            (
                x
                for x in rows
                if (
                    not x["url"]
                    or (
                        x["url"].startswith("/food/")
                        and commons_enabled()
                        and commons_query(x["context"])
                    )
                )
                and x.get("attempted", 0) < now - 86400
                and x["context"][0]
                and len(x["context"][0]) <= 100
                and (
                    generation_enabled()
                    or (commons_enabled() and commons_query(x["context"]))
                )
            ),
            None,
        )
        if not job:
            return
        job["attempted"] = now
        b.put("image_cache", **job)
    query = commons_query(job["context"])
    if commons_enabled() and query:
        try:
            photo = await commons(query)
            if photo:
                raw, mime = await download_photo(photo["url"])
        except (
            httpx.HTTPError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            OSError,
            Image.DecompressionBombError,
        ):
            photo = None
        if photo:
            with db() as b:
                if b.sql(
                    "select id from image_cache where id=?", (job["id"],)
                ).fetchone():
                    b.sql("update image_cache set asset=? where id=?", (raw, job["id"]))
                    b.put(
                        "image_cache",
                        **dict(
                            job,
                            url="/media/" + job["id"],
                            mime=mime,
                            license=photo["license"],
                            credit=photo.get("credit"),
                            original=photo["url"],
                        )
                    )
                    event(b)
            return
    if job["url"] or not generation_enabled():
        return
    try:
        raw, mime = await generate(job["context"])
    except (httpx.HTTPError, ValueError, IndexError, KeyError, TypeError):
        return
    with db() as b:
        if not b.sql("select id from image_cache where id=?", (job["id"],)).fetchone():
            return
        b.sql("update image_cache set asset=? where id=?", (raw, job["id"]))
        b.put("image_cache", **dict(job, url="/media/" + job["id"], mime=mime))
        event(b)


async def worker(db, event):
    while True:
        await asyncio.sleep(5)
        try:
            await process_one(db, event)
        except Exception:
            import logging

            logging.getLogger(__name__).warning(
                "Image resolver paused. Retrying in one minute."
            )
            await asyncio.sleep(60)
