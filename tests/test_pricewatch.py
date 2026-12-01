"""핫딜 판정 로직 테스트(네트워크 없음)."""
import unittest

from pricewatch import core
from pricewatch.notify import chunks

CFG = {
    "rules": {"min_discount": 30},
    "sizes": {"knit": ["L"], "shoes": ["UK 7"]},
    "types": {"Jumpers": "knit", "Shoes": "shoes"},
    "shops": {"s": {"name": "샵", "url": "https://shop.example", "currency": "GBP",
                    "sizes": {"shoes": ["7"]}}},
    "watches": [{"shop": "s"}],
}


def product(ptype="Jumpers", variants=None, vendor="YMC", title="Beat Jumper"):
    return {"title": title, "handle": "beat", "vendor": vendor, "product_type": ptype,
            "options": [{"name": "Size"}, {"name": "Colour"}],
            "variants": variants or []}


def var(size, price, compare=None, available=True):
    return {"option1": size, "option2": "Navy", "price": str(price),
            "compare_at_price": str(compare) if compare else None, "available": available}


class PricewatchTest(unittest.TestCase):
    def test_discount_in_my_size(self):
        d = core.evaluate(product(variants=[var("M", 100, 200), var("L", 120, 200)]), "s", {}, CFG)
        self.assertIsNotNone(d)
        self.assertEqual(d.sizes, ["L"])
        self.assertEqual(d.discount, 40)
        self.assertEqual(d.url, "https://shop.example/products/beat")

    def test_no_alert_when_my_size_sold_out(self):
        p = product(variants=[var("L", 100, 200, available=False), var("M", 100, 200)])
        self.assertIsNone(core.evaluate(p, "s", {}, CFG))

    def test_small_discount_ignored_unless_under_max_price(self):
        p = product(variants=[var("L", 180, 200)])
        self.assertIsNone(core.evaluate(p, "s", {}, CFG))
        self.assertIsNotNone(core.evaluate(p, "s", {"max_price": 190}, CFG))

    def test_shop_specific_shoe_size(self):
        p = product("Shoes", [var("7", 100, 200), var("9", 50, 200)])
        d = core.evaluate(p, "s", {}, CFG)
        self.assertEqual((d.sizes, d.price), (["7"], 100.0))

    def test_watch_filters(self):
        p = product(variants=[var("L", 100, 200)])
        self.assertIsNone(core.evaluate(p, "s", {"vendors": ["Kapital"]}, CFG))
        self.assertIsNone(core.evaluate(p, "s", {"keywords": ["cardigan"]}, CFG))
        self.assertIsNotNone(core.evaluate(p, "s", {"vendors": ["ymc"], "keywords": ["beat"]}, CFG))
        self.assertIsNone(core.evaluate(product("Hats", [var("L", 1, 200)]), "s", {}, CFG))

    def test_new_deals_dedupes_and_realerts_on_drop(self):
        d = core.evaluate(product(variants=[var("L", 100, 200)]), "s", {}, CFG)
        state = {}
        self.assertEqual(len(core.new_deals([d], state, "2026-12-01")), 1)
        self.assertEqual(core.new_deals([d], state, "2026-12-02"), [])
        cheaper = core.evaluate(product(variants=[var("L", 80, 200)]), "s", {}, CFG)
        self.assertEqual(len(core.new_deals([cheaper], state, "2026-12-03")), 1)
        self.assertEqual(state[d.key]["since"], "2026-12-01")
        core.new_deals([], state, "2026-12-04")  # 세일 종료 → 기록 삭제
        self.assertEqual(state, {})

    def test_config_file_is_valid(self):
        cfg = core.load_config()
        self.assertGreaterEqual(len(cfg["watches"]), 1)

    def test_chunks(self):
        self.assertEqual(chunks(["a" * 10, "b" * 10], limit=15), ["a" * 10, "b" * 10])
        self.assertEqual(chunks(["a", "b"]), ["a\n\nb"])


if __name__ == "__main__":
    unittest.main()
