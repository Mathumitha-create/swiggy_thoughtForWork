import json
from pathlib import Path
import unittest

from PIL import Image
import food_images as images


class PhotoCatalog(unittest.TestCase):
    def test_assets_and_credits(self):
        root = Path(__file__).resolve().parents[1] / "frontend/public/photos"
        rows = json.loads((root / "catalog.json").read_text())
        credits = (root / "credits.html").read_text()
        self.assertEqual({r["slug"] for r in rows}, set(images.PHOTO_NAMES))
        for row in rows:
            slug = row["slug"]
            with self.subTest(slug=slug):
                self.assertIn(row["src"], credits)
                self.assertIn(row["licenceUrl"], credits)
                with Image.open(root / (slug + ".webp")) as photo:
                    photo.load()
                    self.assertEqual(photo.size, (row["width"], row["height"]))
                name = images.PHOTO_NAMES[slug].split("|")[0]
                diet = images.PHOTO_CATEGORY[slug][0]
                self.assertEqual(images.licensed(name, diet, "", ""), f"/photos/{slug}.webp")

    def test_source_order_and_conflicts(self):
        url = "https://media.swiggy.com/dish.webp"
        result = images.provider(dict(name="Chicken Rice", isVeg=False, imageUrl=url))
        self.assertEqual([x["url"] for x in result["sources"]],
                         [url, "/photos/chicken-rice.webp", "/food/chicken-rice.webp"])
        self.assertFalse(images.licensed("chicken rice", "Veg", "", ""))
        self.assertFalse(images.licensed("choco truffle cake", "Veg", "", "egg"))
        self.assertFalse(images.licensed("chicken rice", "Non-veg", "italian", ""))
