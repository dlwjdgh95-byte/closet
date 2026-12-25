"""새 옷 큐레이션(closet/curate.py), 상품 찾기, 잡지 만들기."""
import copy
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from closet import curate, data

ROOT = Path(__file__).resolve().parent.parent


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


KNIT = {"name": "에크루 니트", "slot": "top", "category": "knit", "color": {"primary": "ivory", "tone": "light"},
        "formality": 3, "fit": "relaxed", "warmth": 4, "material": "wool", "fabric": {"weave": "knit_mid", "weight": 3}}


class CurateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.base = curate.baseline(cls.closet)

    def test_only_clothes_that_fit_are_counted(self):
        tight = {it["id"] for it in self.closet.items if it.get("fits_now") in ("tight", "too_small")}
        self.assertTrue(tight)
        used = {it["id"] for outfits in self.base["combos"].values() for o in outfits for it in o.items.values()}
        self.assertFalse(tight & used)

    def test_try_on_leaves_the_closet_alone(self):
        before = copy.deepcopy(self.closet.items)
        item = curate.new_item(self.closet, KNIT)
        result = curate.try_on(self.closet, item, self.base)
        self.assertEqual(before, self.closet.items)
        self.assertGreater(result["added"]["한겨울"], 0)
        self.assertEqual(result["added"]["한여름"], 0)

    def test_looks_share_no_clothes(self):
        item = curate.new_item(self.closet, KNIT)
        looks = curate.try_on(self.closet, item, self.base)["looks"]
        self.assertTrue(looks)
        others = [it["id"] for o in looks for it in o.items.values() if it["id"] != item["id"]]
        self.assertEqual(len(others), len(set(others)))
        self.assertTrue(all(item["id"] in [it["id"] for it in o.items.values()] for o in looks))

    def test_stand_ins_include_an_identical_item(self):
        own = next(it for it in self.closet.items if it["slot"] == "bottom")
        self.assertIn(own["id"], [it["id"] for it in curate.stand_ins(self.closet, {**own, "id": "new-001"})])

    def test_bad_specs_are_refused(self):
        for bad in ({}, {**KNIT, "slot": "hat"}, {**KNIT, "warmth": 9}, {**KNIT, "color": "ivory"},
                    {**KNIT, "fabric": {"weave": "없는짜임"}}, {**KNIT, "brand": "없는브랜드"}, "니트"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                curate.new_item(self.closet, bad)


class FindProductsTest(unittest.TestCase):
    def test_needs_word_color_and_stock(self):
        def product(title, variants, images=("x",)):
            return {"title": title, "handle": "h", "product_type": "", "images": list(images),
                    "variants": [{"title": t, "available": a, "price": "1"} for t, a in variants]}
        products = [product("Wool Sweater Ecru", [("S", False), ("L", True)]), product("Wool Sweater Navy", [("L", True)]),
                    product("Ecru Sweater Cardigan", [("L", True)]), product("Sweater", [("Ecru / M", True), ("Navy / M", True)]),
                    product("Ecru Sweater", [("L", False)])]
        found = script("find_products").matches(products, "sweater", "ecru", "cardigan")
        self.assertEqual([(p["title"], [v["title"] for v in stock]) for p, stock in found],
                         [("Wool Sweater Ecru", ["L"]), ("Sweater", ["Ecru / M"])])


class MagazineTest(unittest.TestCase):
    def setUp(self):
        self.mag = script("build_magazine")
        self.closet = data.load()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "2026-12"
        for sub in ("photo", "cut"):
            (self.dir / sub).mkdir(parents=True)
        Image.new("RGB", (80, 100)).save(self.dir / "photo" / "a.jpg")
        Image.new("RGBA", (80, 100)).save(self.dir / "cut" / "knit.webp")
        top, bottom = (next(it["id"] for it in self.closet.items if it["slot"] == s and it.get("photo")) for s in ("top", "bottom"))
        card = {"id": "k1", "short": "가", "brand": "A&B", "name": "<i>니트</i>", "feel": "반듯한", "text": "글", "price": "£1",
                "size": "L", "mat": "울", "shop": "가게", "url": "https://example.com/?a=1&b=2", "cut": "knit", "sub": "a.jpg"}
        self.issue = {"title": "제목", "issue": "12월호", "headline": ["한 줄", "두 줄"], "desc": "설명", "cover": "표지", "intro": "글",
                      "notes": ["알림"], "cover_items": {"knit": "knit"},
                      "sections": [{"id": "s1", "title": "니트", "verdict": "결론", "lede": "앞글", "why": "이유", "axis": ["왼", "오른"],
                                    "wall": "#000", "on": "#fff", "cards": [card], "pick": "선택",
                                    "looks": [{"items": [top, bottom], "scarf": 0, "new": "새", "say": "말"},
                                              {"items": ["knit", top, bottom], "scarf": 1, "new": "새", "say": "말"}]}]}

    def test_builds_a_page_with_every_picture(self):
        (self.dir / "issue.json").write_text(json.dumps(self.issue), encoding="utf-8")
        out = self.dir.parent / "out"
        self.assertEqual(self.mag.main([str(self.dir), str(out)]), 0)
        page = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn("A&amp;B", page)
        self.assertNotIn("<i>니트</i>", page)
        self.assertIn('href="https://example.com/?a=1&amp;b=2"', page)
        self.assertIn('class="s"', page)
        pictures = set(re.findall(r'src="(img/[^"]+)"', page))
        self.assertTrue(pictures)
        self.assertEqual([p for p in pictures if not (out / p).is_file()], [])

    def test_problems_are_named(self):
        card = self.issue["sections"][0]["cards"][0]
        card.update(url="javascript:alert(1)", cut="없음", sub="없음.jpg")
        self.issue["sections"][0]["looks"][0]["items"] = ["top-999"]
        errors = "\n".join(self.mag.check(self.issue, self.closet, self.dir))
        for part in ("https", "cut/없음.webp", "photo/없음.jpg", "top-999"):
            self.assertIn(part, errors)


if __name__ == "__main__":
    unittest.main()
