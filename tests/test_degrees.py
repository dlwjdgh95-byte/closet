"""옷차림마다 버티는 기온과 더워지는 기온, 그날 기온에 맞는지와 그 한마디(closet/degrees.py)."""
import unittest

from closet import data, degrees
from closet.recommend import Outfit

PAD, WOOL_COAT, PEACOAT = "outer-032", "outer-021", "outer-019"
MOLESKIN, INNER_DOWN, DENIM, BOUCLE = "outer-031", "outer-013", "outer-044", "outer-028"
RIB_KNIT, SHIRT, SLACKS, MUFFLER = "top-053", "top-033", "bottom-041", "acc-007"


class DegreesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.by_id = {it["id"]: it for it in cls.closet.items}
        cls.table = degrees.load()

    def outfit(self, **slots):
        return Outfit(items={s: self.by_id[i] for s, i in slots.items()})

    def worn_on_the_19th(self, **more):
        """12-19에 실제로 입은 조합. 이대로는 "너무 춥다", 데님 셔츠 자켓을 겹치니 "딱 좋았어"."""
        return self.outfit(outer=MOLESKIN, top=RIB_KNIT, bottom=SLACKS, accessory=MUFFLER, **more)

    def numbers(self, outfit):
        """(버티는 기온, 더워지기 시작하는 기온)을 반올림한 값."""
        return tuple(round(x) for x in degrees.limits(self.table, degrees.thickness(self.table, outfit)))


class RangeTest(DegreesTest):
    def over_a_knit(self, outer, **more):
        return self.outfit(outer=outer, top=RIB_KNIT, bottom=SLACKS, accessory=MUFFLER, **more)

    def test_matches_the_body_model_it_was_fitted_to(self):
        """JOS-3(몸을 17곳으로 나눈 공개 인체 모형)로 같은 옷을 입혀 걷게 한 값. 짧은 식이 1℃ 안에서 맞아야 합니다."""
        jos3 = [(self.outfit(top=SHIRT, bottom=SLACKS), 12.5, 17.0), (self.outfit(top=RIB_KNIT, bottom=SLACKS), 10.3, 14.2),
                (self.worn_on_the_19th(), 1.3, 8.3), (self.worn_on_the_19th(mid=DENIM), -3.6, .3),
                (self.over_a_knit(WOOL_COAT), -1.9, 5.5), (self.over_a_knit(PEACOAT), -.5, 6.0), (self.over_a_knit(PAD), -6.7, -2.9)]
        for outfit, cold, hot in jos3:
            got = degrees.limits(self.table, degrees.thickness(self.table, outfit))
            self.assertAlmostEqual(got[0], cold, delta=1, msg=str(list(outfit.items)))
            self.assertAlmostEqual(got[1], hot, delta=1, msg=str(list(outfit.items)))

    def test_a_warm_chest_is_not_heat_while_the_rest_is_barely_warm_enough(self):
        """겹겹이 껴입으면 몸통만은 아주 추운 날에도 덥지만, 얼굴과 다리가 시린 동안은 덥다고 느끼지 않습니다. 앞은 JOS-3의 추위, 뒤는 몸통."""
        for outfit, cold, chest in ((self.worn_on_the_19th(mid=DENIM, inner=SHIRT), -5.8, -5.3), (self.over_a_knit(WOOL_COAT, mid=INNER_DOWN), -7.9, -7.2),
                                    (self.over_a_knit(PAD, mid=INNER_DOWN, inner=SHIRT), -11.4, -20.8)):
            got = degrees.limits(self.table, degrees.thickness(self.table, outfit))
            self.assertAlmostEqual(got[0], cold, delta=1)
            self.assertLess(chest, cold + 3)
            self.assertAlmostEqual(got[1], got[0] + 3)

    def test_a_down_jacket_is_the_warmest_thing_to_put_on(self):
        """온몸을 넓이대로 똑같이 세면 다리까지 덮는 울 코트가 노스페이스 패딩보다 따뜻하다고 나왔습니다."""
        colds = {i: self.numbers(self.over_a_knit(i))[0] for i in (PAD, WOOL_COAT, PEACOAT, MOLESKIN)}
        self.assertLessEqual(colds.pop(PAD), min(colds.values()) - 3)

    def test_the_front_of_an_outer_opens_but_a_layer_under_it_does_not(self):
        """같은 패딩도 겉에 입으면 앞을 열 수 있어 늦게 더워지고, 속에 받치면 그대로 덥습니다."""
        over, under = (degrees.limits(self.table, degrees.thickness(self.table, self.outfit(top=SHIRT, bottom=SLACKS, **{slot: INNER_DOWN})))
                       for slot in ("outer", "mid"))
        self.assertAlmostEqual(over[0], under[0])
        self.assertGreater(over[1], under[1] + 3)

    def test_one_more_layer_on_the_chest_brings_heat_sooner_than_it_keeps_out_cold(self):
        base = self.numbers(self.worn_on_the_19th())
        for more in (dict(inner=SHIRT), dict(mid=DENIM)):
            cold, hot = self.numbers(self.worn_on_the_19th(**more))
            self.assertGreater(base[1] - hot, base[0] - cold)

    def test_what_the_user_said(self):
        self.assertGreater(self.numbers(self.worn_on_the_19th())[0], -1)                     # 12-19 낮 -1℃ "너무 춥다"
        cold, hot = self.numbers(self.worn_on_the_19th(mid=DENIM))
        self.assertTrue(cold <= -2 and -1 <= hot)                                            # 같은 날 데님을 겹치니 "딱 좋았어"
        for layered in (dict(outer="outer-021", top="top-058", inner="top-018", bottom="bottom-033", accessory=MUFFLER),
                        dict(outer="outer-034", mid="outer-033", top="top-020", bottom="bottom-028", accessory=MUFFLER),
                        dict(outer=MOLESKIN, top="top-060", inner="top-045", bottom="bottom-053"),
                        dict(outer="outer-012", top="top-059", inner=SHIRT, bottom="bottom-018", accessory="acc-006"),
                        dict(outer="outer-015", mid="outer-041", top="top-034", bottom="bottom-043")):
            self.assertLess(self.numbers(self.outfit(**layered))[1], 6)                       # 12-08 카드 다섯 벌, 6~7℃ "너무 덥다"

    def test_items_only_attached_for_show_do_not_count(self):
        o = self.outfit(top=SHIRT, bottom=SLACKS, outer=PAD)
        o.loose = ("outer",)
        self.assertEqual(self.numbers(o), self.numbers(self.outfit(top=SHIRT, bottom=SLACKS)))


class ThicknessTest(DegreesTest):
    def keeps_out(self, item, **under):
        """이 옷을 하나 더 입으면 몇 ℃ 더 버티는지. under를 비우면 티셔츠와 바지에 더합니다."""
        worn = self.outfit(**(under or {"bottom": SLACKS})).items
        less = {s: it for s, it in worn.items() if s != item["slot"]}
        cold = [degrees.limits(self.table, degrees.thickness(self.table, Outfit(items=items)))[0]
                for items in (less, {**less, "new": item})]
        return cold[0] - cold[1]

    def test_every_garment_counts_but_a_bag_does_not(self):
        for it in self.closet.items:
            self.assertGreater(self.keeps_out(it), .5, it["id"])
        self.assertEqual(self.keeps_out({"slot": "accessory", "category": "bag"}), 0)

    def test_thicker_or_longer_counts_more(self):
        order = [PAD, WOOL_COAT, PEACOAT, MOLESKIN, DENIM, RIB_KNIT, SHIRT, MUFFLER]
        self.assertEqual(sorted(order, key=lambda i: -self.keeps_out(self.by_id[i])), order)

    def test_new_kind_of_garment_falls_back_to_its_place_and_warmth(self):
        new = {"slot": "outer", "category": "처음 보는 종류"}
        self.assertLess(self.keeps_out(dict(new, warmth=2)), self.keeps_out(dict(new, warmth=5)))

    def test_thin_version_of_a_thick_kind_is_never_less_than_nothing(self):
        """다운은 보온도 한 단계의 두께 차이가 커서, 얇은 것을 등록해도 두께가 0 아래로 내려가면 안 됩니다."""
        for warmth in (1, 2, 3):
            self.assertGreater(self.keeps_out(dict(self.by_id[INNER_DOWN], warmth=warmth), top=SHIRT, bottom=SLACKS), 0)

    def test_same_garment_counts_less_over_other_layers(self):
        """사용자 12-23: "이게 단순 합산은 아닐거같아"."""
        denim = dict(self.by_id[DENIM], slot="mid")
        self.assertLess(self.keeps_out(denim, outer=MOLESKIN, top=RIB_KNIT, bottom=SLACKS), self.keeps_out(denim))


class DayTest(DegreesTest):
    """그날 아침·저녁 기온에 맞는지(misses)와 그것을 옮긴 말(verdict, tip)."""

    GOOD = "오늘 딱 좋아요"

    def says(self, outfit, *outside):
        return degrees.verdict(self.table, outfit, outside)

    def tip(self, outfit, *outside):
        return degrees.tip(self.table, outfit, outside)

    def boucle(self, **more):
        """사용자가 "이게 뭔소린지 이해가 안되네"라고 한 12-23의 조합."""
        return self.outfit(outer=BOUCLE, top="top-019", bottom="bottom-051", accessory=MUFFLER, **more)

    def test_good_when_neither_cold_nor_hot(self):
        o = self.worn_on_the_19th()                                                 # 1℃~8℃
        self.assertEqual(self.says(o, ("아침", 2), ("저녁", 4)), self.GOOD)
        self.assertEqual(self.says(o, ("아침", 0), ("저녁", 9)), self.GOOD)            # 1℃ 어긋난 것은 맞는 것으로 봄
        self.assertEqual(degrees.misses(self.table, o, [("아침", 0), ("저녁", 9)]), (0, 0))
        self.assertEqual(self.tip(o, ("아침", 2), ("저녁", 4)), "")

    def test_silent_without_a_temperature_to_compare(self):
        self.assertEqual(self.says(self.worn_on_the_19th()), "")
        self.assertEqual(self.tip(self.worn_on_the_19th()), "")

    def test_the_inner_down_the_user_asked_about(self):
        """사용자 12-23: "이너다운이 빠져야하잖아 추천에서"."""
        day = (("아침", 2), ("저녁", 4))
        self.assertEqual(self.says(self.boucle(mid=INNER_DOWN), *day), "오늘은 더워요")
        self.assertEqual(self.says(self.boucle(), *day), self.GOOD)

    def test_names_the_time_of_day_when_only_one_is_off(self):
        self.assertEqual(self.says(self.worn_on_the_19th(), ("아침", -4), ("저녁", 2)), "아침엔 추워요")
        self.assertEqual(self.says(self.worn_on_the_19th(), ("아침", 2), ("저녁", -4)), "저녁엔 추워요")
        self.assertEqual(self.says(self.worn_on_the_19th(mid=DENIM), ("아침", -1), ("저녁", 5)), "저녁엔 더워요")
        self.assertEqual(self.says(self.worn_on_the_19th(), ("아침", -5), ("저녁", -4)), "오늘은 추워요")

    def test_a_little_when_it_is_within_the_error_of_the_model(self):
        self.assertEqual(self.says(self.worn_on_the_19th(), ("아침", -2), ("저녁", 2)), "아침엔 조금 추워요")
        self.assertEqual(self.says(self.worn_on_the_19th(mid=DENIM), ("아침", 0), ("저녁", 3)), "저녁엔 조금 더워요")

    def test_cold_morning_and_hot_evening(self):
        o = self.worn_on_the_19th(mid=DENIM, inner=SHIRT)                           # 영하 6℃~영하 3℃
        self.assertEqual(self.says(o, ("아침", -10), ("저녁", 1)), "아침엔 춥고 저녁엔 더워요")
        self.assertEqual(self.says(o, ("아침", -9), ("저녁", 1)), "아침엔 조금 춥고 저녁엔 더워요")
        self.assertEqual(self.says(o, ("아침", -10), ("저녁", -1)), "아침엔 춥고 저녁엔 조금 더워요")
        self.assertEqual(self.says(o, ("아침", -9), ("저녁", -1)), "아침엔 조금 춥고 저녁엔 조금 더워요")
        self.assertEqual(self.tip(o, ("아침", -10), ("저녁", 1)), "")

    def test_heat_that_goes_away_by_opening_the_outer_does_not_count(self):
        """아침에 맞는 자켓 한 벌은 저녁에 더우면 벗으면 됩니다. 속에 겹쳐 입은 것은 벗기 어려우니 저녁까지 봅니다."""
        jacket = self.outfit(outer=DENIM, top=SHIRT, bottom=SLACKS)                  # 6℃~13℃
        self.assertEqual(self.says(jacket, ("아침", 10), ("저녁", 17)), self.GOOD)
        self.assertEqual(self.says(jacket, ("아침", 20), ("저녁", 24)), "오늘은 더워요")
        layered = self.worn_on_the_19th(inner=SHIRT)                                # 영하 2℃~2℃
        self.assertEqual(self.says(layered, ("아침", 1), ("저녁", 8)), "저녁엔 더워요")

    def test_hot_all_day_is_more_than_hot_in_the_evening(self):
        def all_day(outfit, *outside):
            return degrees.hot_all_day(self.table, outfit, outside)
        layered = self.worn_on_the_19th(inner=SHIRT)                                # 영하 2℃~2℃
        self.assertTrue(all_day(self.boucle(mid=INNER_DOWN), ("아침", 2), ("저녁", 4)))
        self.assertFalse(all_day(layered, ("아침", 1), ("저녁", 8)))
        self.assertFalse(all_day(layered, ("아침", 5), ("저녁", 5)))                   # "오늘은 조금 더워요"
        self.assertFalse(all_day(layered, ("아침", -9), ("저녁", -9)))

    def test_nothing_to_say_about_heat_when_there_is_nothing_to_take_off(self):
        """여름엔 셔츠 한 장도 걸으면 덥습니다. 맞는다고도, 덥다고도 적지 않습니다."""
        summer = (("아침", 24), ("저녁", 27))
        self.assertEqual(degrees.misses(self.table, self.outfit(top=SHIRT, bottom=SLACKS), summer), (0, 0))
        self.assertEqual(self.says(self.outfit(top=SHIRT, bottom=SLACKS), *summer), "")

    def test_long_johns_are_the_only_thing_left_to_suggest(self):
        """옷장에 있는 겹은 조합에 이미 더해져 나오므로(closet/dress.py), 말로는 옷장에 없는 내복만 권합니다."""
        o = self.worn_on_the_19th()
        self.assertEqual(self.tip(o, ("아침", -1), ("저녁", 2)), "내복 바지를 입으면 딱 좋아요.")
        self.assertEqual(self.tip(o, ("아침", -3), ("저녁", 2)), "내복 바지를 입어도 조금 추워요.")
        self.assertEqual(self.tip(o, ("아침", -13), ("저녁", -9)), "내복 바지를 입어도 추워요.")
        self.assertEqual(self.tip(self.outfit(top=SHIRT, bottom=SLACKS), ("아침", 4), ("저녁", 9)), "")     # 영하가 아니면 권하지 않음
        self.assertEqual(self.tip(self.boucle(mid=INNER_DOWN), ("아침", 2), ("저녁", 4)), "")


if __name__ == "__main__":
    unittest.main()
