"""새 옷 큐레이션(closet/curate.py), 상품 찾기, 잡지 만들기."""
import copy
import csv
import http.client
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

    def test_clothes_on_hold_are_not_counted_as_wearable(self):
        first = next(it for it in self.closet.items if not it.get("fits_now") and "on_hold" not in it)
        held = data.replace(self.closet, items=[dict(first, on_hold="수선 전")])
        self.assertEqual(curate.fitting(held).items, [])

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
                    {**KNIT, "fabric": {"weave": "없는짜임"}}, {**KNIT, "brand": "없는브랜드"}, {**KNIT, "mood_override": "workwear"}, {**KNIT, "setup_with": "outer-001"}, {**KNIT, "mood_override": ["없는무드"]},
                    {**KNIT, "shape": {"length": "없는기장"}}, "니트"):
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


    def test_a_cut_off_list_is_not_kept(self):
        find = script("find_products")
        first = [{"title": str(n)} for n in range(250)]
        pages = [io.BytesIO(json.dumps({"products": first}).encode()), http.client.IncompleteRead(b"")]
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(find.urllib.request, "urlopen", side_effect=pages):
                self.assertEqual(find.fetch("shop", Path(tmp)), (first, False))
            self.assertEqual(list(Path(tmp).iterdir()), [])
            full = [io.BytesIO(json.dumps({"products": first}).encode()) for _ in range(find.PAGES)]
            with mock.patch.object(find.urllib.request, "urlopen", side_effect=full):
                self.assertFalse(find.fetch("shop", Path(tmp))[1])
            (Path(tmp) / "shop.json").write_text("{깨짐", encoding="utf-8")
            with mock.patch.object(find.urllib.request, "urlopen", side_effect=[io.BytesIO(b'{"products": []}')]):
                self.assertEqual(find.fetch("shop", Path(tmp)), ([], True))


class MagazineTest(unittest.TestCase):
    def setUp(self):
        self.mag = script("build_magazine")
        self.closet = data.real_only(data.load())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "2026-12"
        for sub in ("photo", "cut"):
            (self.dir / sub).mkdir(parents=True)
        Image.new("RGB", (80, 100)).save(self.dir / "photo" / "a.jpg")
        Image.new("RGBA", (80, 100)).save(self.dir / "cut" / "knit.webp")
        top, bottom = (next(it["id"] for it in self.closet.items if it["slot"] == s and it.get("photo")) for s in ("top", "bottom"))
        card = {"id": "k1", "brand": "A&B", "name": "<i>니트</i>", "feel": "반듯한", "text": "글", "size": "L", "mat": "울",
                "shop": "가게", "url": "https://example.com/?a=1&b=2", "cut": "knit",
                "buy": {"id": "2026-12-01", "type": "니트", "product_name": "Knit", "color": "Ecru", "size": ["L", "XL"],
                        "price": 100, "currency": "GBP", "checked_on": "2026-12-25", "price_krw": 170000, "tax": "한도 초과"}}
        self.issue = {"title": "제목", "month": "2026-12", "desc": "설명", "notes": ["알림"],
                      "sections": [{"id": "s1", "title": "니트", "cards": [card],
                                    "looks": [{"items": [top, bottom], "scarf": 0, "new": "새", "say": "말"},
                                              {"items": ["knit", top, bottom], "scarf": 1, "new": "새", "say": "말"}]}]}
        (self.dir / "pages.py").write_text(
            "def pages(m):\n"
            "    return ['<h2>지면</h2>', m.rail(['k1'], {'k1': m.photo('a', 60, (0, 0, 1, .5), '사진')}, '니트'),\n"
            "            m.looks('s1'), m.shots([('a', 'full', '설명')]), m.catalog(), m.total('k1')[0]]\n", encoding="utf-8")

    def test_builds_a_page_with_every_picture(self):
        (self.dir / "issue.json").write_text(json.dumps(self.issue), encoding="utf-8")
        out = self.dir.parent / "out"
        self.assertEqual(self.mag.main([str(self.dir), str(out)]), 0)
        page = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn("A&amp;B", page)
        self.assertNotIn("<i>니트</i>", page)
        self.assertIn('href="https://example.com/?a=1&amp;b=2"', page)
        self.assertIn('class="s"', page)
        self.assertIn("면세 한도 초과", page)
        pictures = set(re.findall(r'src="(img/[^"]+)"', page))
        self.assertTrue(pictures)
        self.assertEqual([p for p in pictures if not (out / p).is_file()], [])

        with open(self.dir / "products.csv", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([tuple(r) for r in rows], [self.mag.BUY_COLUMNS])
        self.assertEqual((rows[0]["id"], rows[0]["issue"], rows[0]["brand"], rows[0]["size"], rows[0]["max_price"]),
                         ("2026-12-01", "2026-12", "A&B", "L | XL", ""))

    def test_photos_keep_their_background_and_direction(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        Image.new("RGBA", (40, 40)).save(self.dir / "photo" / "clear.png")
        Image.new("RGB", (200, 100)).save(self.dir / "photo" / "side.jpg", exif=exif)
        mag = self.mag.Magazine(self.issue, self.closet, self.dir, self.dir.parent / "out")

        def saved(name):
            return Image.open(mag.out / re.search(r'src="([^"]+)"', mag.photo(name)).group(1))
        with saved("clear") as im:
            self.assertGreater(min(im.getpixel((5, 5))), 250)
        with saved("side") as im:
            self.assertEqual(im.size, (100, 200))

    def test_problems_are_named(self):
        card = self.issue["sections"][0]["cards"][0]
        card.update(url="javascript:alert(1)", cut="없음")
        self.issue["sections"][0]["looks"][0]["items"] = ["top-999"]
        self.issue["sections"][0]["looks"][1]["items"] = ["acc-006", "outer-016", "top-053", "bottom-038"]
        self.issue["sections"][0]["looks"][1]["scarf"] = 0
        card["buy"].update(shipping_krw="20만", tax="모름", 총액=1)
        del card["buy"]["price"], card["buy"]["price_krw"], self.issue["month"]
        (self.dir / "pages.py").unlink()
        errors = "\n".join(self.mag.check_products(self.issue) + self.mag.check(self.issue, self.closet, self.dir))
        for part in ("https", "cut/없음.webp", "top-999", "scarf", "buy.price ", "month", "buy.shipping_krw", "buy.tax", "총액",
                     "pages.py", "buy.price_krw"):
            self.assertIn(part, errors)

    def test_candidates_need_no_photos_or_prose(self):
        """쇼핑에 먼저 보내는 후보 목록은 글과 사진이 없어도 만들어집니다."""
        card = self.issue["sections"][0]["cards"][0]
        for k in ("feel", "text", "size", "mat", "cut"):
            del card[k]
        del card["buy"]["price_krw"]
        (self.dir / "pages.py").unlink()
        (self.dir / "issue.json").write_text(json.dumps(self.issue), encoding="utf-8")
        self.assertEqual(self.mag.main([str(self.dir), "--candidates"]), 0)
        with open(self.dir / "products.csv", encoding="utf-8-sig", newline="") as f:
            self.assertEqual([r["id"] for r in csv.DictReader(f)], ["2026-12-01"])

    def test_verified_values_replace_ours(self):
        """쇼핑이 확인한 값이 가격과 총액을 대신하고, 빈칸은 우리 값을 지우지 않습니다."""
        (self.dir / "issue.json").write_text(json.dumps(self.issue), encoding="utf-8")
        verified = self.dir / self.mag.VERIFIED_FILE
        verified.write_text("id,price,currency,tax,total_krw,size_stock,note,url\n"
                            "2026-12-01,90,GBP,한도 초과,\"234,000\",있음,쇼핑 메모,\n", encoding="utf-8")
        out = self.dir.parent / "out"
        self.assertEqual(self.mag.main([str(self.dir), str(out)]), 0)
        page = (out / "index.html").read_text(encoding="utf-8")
        for part in ("£90", "받아 보기까지 약 23만 원", "배송비와 예상 세금 포함", "https://example.com/"):
            self.assertIn(part, page)
        self.assertNotIn("면세 한도 초과", page)
        with open(self.dir / "products.csv", encoding="utf-8-sig", newline="") as f:
            row = next(csv.DictReader(f))
        self.assertEqual((row["price"], row["total_krw"], row["size_stock"], row["price_krw"], row["note"]),
                         ("90", "234000", "있음", "153000", ""))

    def verify(self, *rows):
        """rows는 {칸: 값}. 처음 값(£100, 정가 £200, 옛 총액)에서 시작해 상품과 문제 목록을 돌려줍니다."""
        issue = json.loads(json.dumps(self.issue))
        issue["sections"][0]["cards"][0]["buy"].update(list_price=200, total_krw=191484, shipping_krw=5000)
        path = self.dir / self.mag.VERIFIED_FILE
        with open(path, "w", encoding="utf-8", newline="") as f:
            out = csv.DictWriter(f, ["id", *self.mag.VERIFIED])
            out.writeheader()
            out.writerows({"id": "2026-12-01", **row} for row in rows)
        errors = self.mag.apply_verified(issue, path)
        return issue["sections"][0]["cards"][0]["buy"], "\n".join(errors + self.mag.check(issue, self.closet, self.dir))

    def test_verified_values_never_mix_with_stale_ones(self):
        buy, errors = self.verify({"price": 184800, "currency": "krw", "tax": "판매가에 포함"})   # 한국 판매가로 바뀜
        self.assertEqual((errors, self.mag.price(buy), buy.get("price_krw"), buy.get("total_krw")), ("", "184,800원", None, None))
        self.assertIn("배송비 별도", self.mag.due(buy))

        buy, errors = self.verify({"price": 110, "currency": "EUR", "total_krw": 230000})   # 다른 외화
        self.assertEqual((errors, buy["total_krw"]), ("", 230000))

        _, errors = self.verify({"currency": "KRW"})   # 통화만 바뀌고 값이 없음
        self.assertIn("price가 없음", errors)

        buy, _ = self.verify({"price": 220})   # 할인이 끝남
        self.assertEqual((self.mag.price(buy), buy.get("total_krw"), buy.get("shipping_krw"), buy["price_krw"]), ("£220", None, None, 374000))
        buy, _ = self.verify({"price": 150, "shop": "가게"})   # 같은 매장 이름을 다시 적어도 정가는 남음
        self.assertEqual(self.mag.price(buy), "£150 (정가 £200)")
        buy, _ = self.verify({"shop": "다른 매장"})
        self.assertEqual((buy.get("total_krw"), buy.get("tax"), self.mag.price(buy)), (None, None, "£100"))
        buy, _ = self.verify({"size_stock": "있음"})   # 값이 그대로면 총액도 그대로
        self.assertEqual(buy["total_krw"], 191484)

        _, errors = self.verify({"id": "2026-12-99", "price": 1}, {"price": "싸다", "tax": "몰라"})
        for part in ("2026-12-99", "숫자", "buy.tax"):
            self.assertIn(part, errors)

    def test_total_never_mixes_goods_and_delivered_prices(self):
        card = self.issue["sections"][0]["cards"][0]
        self.issue["sections"][0]["cards"].append({**card, "id": "k2", "buy": {
            **card["buy"], "id": "2026-12-02", "price": 184800, "currency": "KRW", "total_krw": 250000}})
        mag = self.mag.Magazine(self.issue, self.closet, self.dir, self.dir.parent / "out")
        self.assertEqual(mag.total("k1", "k2"), ("약 35만 원", False))
        self.assertEqual(mag.total("k2"), ("약 25만 원", True))

    def test_close_crops_are_different_files(self):
        mag = self.mag.Magazine(self.issue, self.closet, self.dir, self.dir.parent / "out")
        self.assertNotEqual(mag.photo("a", 60, (0, .28, 1, 1)), mag.photo("a", 60, (0, .285, 1, 1)))


if __name__ == "__main__":
    unittest.main()
