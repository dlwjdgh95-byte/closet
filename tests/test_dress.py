"""저장된 조합을 그날 아침·저녁 기온에 맞춰 입히고 고르기(closet/dress.py)."""
import copy
import unittest

from closet import data, degrees, dress
from closet.recommend import Outfit

WOOL_COAT, MOLESKIN, BOUCLE = "outer-021", "outer-031", "outer-028"
INNER_DOWN, DENIM = "outer-013", "outer-044"
RIB_KNIT, SHIRT, SLACKS, MUFFLER = "top-053", "top-033", "bottom-041", "acc-007"
MILD = (("아침", 2), ("저녁", 4))          # 12-23. 낮·밤 체감 평균 6℃
GOOD = "오늘 딱 좋아요"


class DayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.by_id = {it["id"]: it for it in cls.closet.items}
        cls.table = degrees.load()

    def outfit(self, total=.95, **slots):
        return Outfit(items={s: self.by_id[i] for s, i in slots.items()}, needs_inner="inner" in slots, total=total)

    def boucle(self, total=.95, **more):
        """사용자가 "이너다운이 빠져야하잖아 추천에서"라고 한 12-23의 조합."""
        return self.outfit(total, outer=BOUCLE, top="top-019", bottom="bottom-051", accessory=MUFFLER, **more)

    def coat(self, **more):
        return self.outfit(outer=WOOL_COAT, top=RIB_KNIT, bottom=SLACKS, accessory=MUFFLER, **more)

    def combos(self, outfits, outside, temp, keep=None, rain=False, closet=None):
        return dress.Day(closet or self.closet, temp, rain, outside).combos(outfits, keep)

    def ids(self, outfit):
        return {s: it["id"] for s, it in outfit.items.items()}

    def says(self, outfit, outside):
        return degrees.verdict(self.table, outfit, outside)

    def test_an_inner_down_nobody_needs_today_comes_off(self):
        got, = self.combos([self.boucle(mid=INNER_DOWN)], MILD, 6)
        self.assertEqual(self.ids(got), self.ids(self.boucle()))
        self.assertEqual(self.says(got, MILD), GOOD)
        self.assertGreaterEqual(got.total, .9)

    def test_new_combos_come_before_the_ones_shown_this_week(self):
        """사용자 12-23: 날씨가 비슷한 날마다 같은 조합이 되풀이되는 것을 고치기로 함. 머플러만 바꾼 것은 새 조합이 아닙니다."""
        shirts = ("top-019", "top-033", "top-026", "top-030", "top-018")
        rows = [self.outfit(.97 - n / 100, outer=BOUCLE, top=top, bottom="bottom-051", accessory=MUFFLER) for n, top in enumerate(shirts)]
        def tops(shown):
            got = dress.Day(self.closet, 6, False, MILD).combos(rows, BOUCLE, shown)
            return [o.items["top"]["id"] for o in got]
        look = lambda top: frozenset((BOUCLE, top, "bottom-051"))
        self.assertEqual(tops({}), list(shirts))
        self.assertEqual(tops({look("top-019"): 5, look("top-033"): 2}), ["top-026", "top-030", "top-018", "top-019", "top-033"])
        self.assertEqual(tops({look("top-019"): 1, look("top-033"): 1}), ["top-026", "top-030", "top-018"])       # 어제 것은 뺌
        self.assertEqual(tops({look(t): 1 for t in shirts[:4]})[0], "top-018")
        self.assertEqual(len(tops({look(t): 1 for t in shirts[:4]})), dress.ps.FEWEST)                             # 새 것이 모자랄 때만 어제 것으로 채움

    def test_a_combo_that_fits_is_left_alone(self):
        got, = self.combos([self.boucle()], MILD, 6)
        self.assertEqual((self.ids(got), got.total), (self.ids(self.boucle()), .95))

    def test_the_garment_that_was_asked_for_stays_on(self):
        cool = (("아침", 0), ("저녁", 3))
        got, = self.combos([self.boucle(mid=INNER_DOWN)], cool, 6, keep=INNER_DOWN)
        self.assertEqual(got.items["mid"]["id"], INNER_DOWN)
        got, = self.combos([self.boucle(mid=INNER_DOWN)], cool, 6)
        self.assertNotIn("mid", got.items)

    def test_a_garment_that_is_hot_all_day_is_not_offered(self):
        """다른 겹을 다 빼도 그 옷 때문에 온종일 더우면 오늘 입을 옷이 아닙니다. 아침에는 맞고 저녁에만 더운 날은 내놓습니다."""
        self.assertEqual(self.combos([self.boucle(mid=INNER_DOWN)], MILD, 6, keep=INNER_DOWN), [])
        swing = (("아침", -3), ("저녁", 4))
        got, = self.combos([self.boucle(mid=INNER_DOWN)], swing, 6, keep=INNER_DOWN)
        self.assertEqual(self.says(got, swing), "저녁엔 더워요")

    def test_a_shirt_goes_under_the_knit_when_that_is_enough(self):
        """12-19 사용자: "셔츠 한 장 받쳐 입었으면 좋았겠다"."""
        cold = (("아침", -1), ("저녁", -1))
        coat = self.outfit(outer="outer-019", top=RIB_KNIT, bottom=SLACKS, accessory=MUFFLER)       # 피코트, 영하 1℃까지
        got, = self.combos([coat], (("아침", -3), ("저녁", -1)), -1)
        self.assertIn("inner", got.items)
        self.assertNotIn("mid", got.items)
        self.assertEqual(self.says(got, (("아침", -3), ("저녁", -1))), GOOD)
        same, = self.combos([coat], cold, -1)
        self.assertNotIn("inner", same.items)                                       # 필요 없으면 더하지 않음

    def test_a_layer_goes_under_the_coat_on_a_very_cold_day(self):
        snap = (("아침", -8), ("저녁", -8))
        got, = self.combos([self.coat()], snap, -8)
        self.assertIn("mid", got.items)
        self.assertEqual(self.says(got, snap), GOOD)

    def test_only_combos_that_fit_are_shown_when_there_are_any(self):
        hot = self.outfit(.99, outer="outer-012", top="top-059", inner=SHIRT, mid=INNER_DOWN, bottom="bottom-018")
        got = self.combos([hot, self.boucle()], MILD, 6, keep=INNER_DOWN)
        self.assertEqual([self.ids(o) for o in got], [self.ids(self.boucle())])

    def test_the_closest_few_when_nothing_fits(self):
        snap = (("아침", -13), ("저녁", -9))
        knits = [dict(top=RIB_KNIT), dict(top="top-051"), dict(top="top-063"), dict(top="top-057", inner=SHIRT), dict(top="top-060", inner=SHIRT)]
        got = self.combos([self.outfit(outer=WOOL_COAT, bottom=SLACKS, accessory=MUFFLER, **k) for k in knits], snap, -9)
        self.assertEqual(len(got), dress.CLOSEST)
        for o in got:
            self.assertIn(self.says(o, snap), ("아침엔 조금 추워요", "아침엔 추워요"))
            self.assertEqual(o.items["mid"]["id"], INNER_DOWN)                      # 옷장에 있는 것은 이미 더 입음
            self.assertEqual(degrees.tip(self.table, o, snap), "내복 바지를 입어도 조금 추워요.")
        self.assertEqual([o.weather_gap for o in got], sorted(o.weather_gap for o in got))
        self.assertGreater(got[0].weather_gap, 0)

    def test_layers_are_not_piled_until_the_evening_is_hot(self):
        swing = (("아침", -13), ("저녁", -2))
        got, = self.combos([self.coat(inner=SHIRT)], swing, -4)
        self.assertEqual(self.says(got, swing), "아침엔 추워요")
        self.assertNotEqual(got.items.get("mid", {}).get("id"), INNER_DOWN)          # 더하면 영하 10℃까지 버티지만 영하 7℃부터 더움

    def test_nothing_is_taken_off_below_the_thickness_the_user_asked_for(self):
        """평균 체감 3℃ 아래에는 자켓과 니트만으로는 얇습니다(12-19·12-21 "너무 춥다"). 덥다고 나와도 이너 다운을 빼지 않습니다."""
        o = self.outfit(outer=BOUCLE, mid=INNER_DOWN, top=RIB_KNIT, bottom="bottom-051", accessory=MUFFLER)
        swing = (("아침", -3), ("저녁", 4))
        got, = self.combos([o], swing, 2)
        self.assertIn("mid", got.items)
        self.assertEqual(self.says(got, swing), "저녁엔 더워요")
        got, = self.combos([o], swing, 6)
        self.assertNotIn("mid", got.items)

    def test_combos_too_thick_for_the_average_of_the_day_stay_out(self):
        """한 단계 추운 구간에서 가져온 조합도 오늘 구간의 두께 규칙(scoring.yaml)을 지켜야 합니다."""
        self.assertEqual(self.combos([self.coat()], (("아침", 4), ("저녁", 13)), 8.5), [])

    def test_no_fourth_sleeve(self):
        """셔츠+니트+블레이저(가디건)+코트는 소매가 네 겹이라 짜지 않습니다."""
        got = self.combos([self.coat(), self.coat(inner=SHIRT)], (("아침", -20), ("저녁", -20)), -9)
        for o in got:
            self.assertFalse("inner" in o.items and o.items.get("mid", {}).get("category") in ("blazer", "cardigan"), self.ids(o))

    def test_only_what_can_be_worn_today_is_added(self):
        snap = (("아침", -20), ("저녁", -20))
        closet = copy.deepcopy(self.closet)
        for it in closet.items:
            if it["id"] == INNER_DOWN:
                it["fits_now"] = "too_small"
            elif it["slot"] == "outer":
                it["material"] = "suede"
        got, = self.combos([self.coat()], snap, -9, rain=True, closet=closet)
        self.assertNotIn("mid", got.items)

    def test_a_change_that_looks_worse_is_not_made(self):
        closet = copy.deepcopy(self.closet)
        closet.scoring["daily"]["item_min_score"] = 1.01
        got, = self.combos([self.boucle(mid=INNER_DOWN)], (("아침", -1), ("저녁", 3)), 6, closet=closet)
        self.assertIn("mid", got.items)

    def test_the_same_clothes_are_shown_once(self):
        got = self.combos([self.boucle(mid=INNER_DOWN), self.boucle(mid="outer-033"), self.boucle()], MILD, 6)
        self.assertEqual(len({frozenset(self.ids(o).values()) for o in got}), len(got))
        self.assertEqual(sum(self.ids(o) == self.ids(self.boucle()) for o in got), 1)

    def test_mild_and_hot_days_keep_their_combos_as_they_are(self):
        jacket = self.outfit(outer=DENIM, top=SHIRT, bottom=SLACKS)
        got, = self.combos([jacket], (("아침", 10), ("저녁", 17)), 12)
        self.assertEqual(self.ids(got), self.ids(jacket))
        self.assertFalse(dress.Day(self.closet, 12, False, ()).cold)
        self.assertTrue(dress.Day(self.closet, 6, False, ()).cold)


if __name__ == "__main__":
    unittest.main()
