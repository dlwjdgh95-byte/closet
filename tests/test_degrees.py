"""옷차림마다 쾌적한 기온('몇 도까지'와 '몇 도부터 더움')과 옷마다 +℃(closet/degrees.py)."""
import unittest

from closet import data, degrees
from closet.recommend import Outfit

PAD, WOOL_COAT, PEACOAT = "outer-032", "outer-021", "outer-019"
MOLESKIN, INNER_DOWN, DENIM = "outer-031", "outer-013", "outer-044"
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
        return degrees.until(self.table, outfit), degrees.hot_from(self.table, outfit)

    def advice(self, outfit, *outside):
        return degrees.advice(self.closet, self.table, outfit, outside)


class RangeTest(DegreesTest):
    def test_numbers_told_to_the_user(self):
        self.assertEqual(self.numbers(self.worn_on_the_19th()), (1, 7))
        self.assertEqual(self.numbers(self.worn_on_the_19th(inner=SHIRT)), (-1, 3))
        self.assertEqual(self.numbers(self.worn_on_the_19th(mid=DENIM)), (-3, 1))

    def test_matches_the_body_model_it_was_fitted_to(self):
        """JOS-3(몸을 17곳으로 나눈 공개 인체 모형)로 같은 옷을 입혀 걷게 한 값. 짧은 식이 1℃ 안에서 맞아야 합니다."""
        coat = dict(outer=WOOL_COAT, top=RIB_KNIT, bottom=SLACKS, accessory=MUFFLER)
        jos3 = [(self.outfit(top=SHIRT, bottom=SLACKS), 8.2, 19.1), (self.outfit(top=RIB_KNIT, bottom=SLACKS), 6.4, 16.5),
                (self.worn_on_the_19th(), .6, 7.3), (self.worn_on_the_19th(mid=DENIM), -2.5, .4),
                (self.worn_on_the_19th(mid=DENIM, inner=SHIRT), -3.4, -4.5), (self.outfit(**coat), -4.8, 3.0),
                (self.outfit(**coat, mid=INNER_DOWN), -8.1, -8.1),
                (self.outfit(outer=PAD, top=RIB_KNIT, bottom=SLACKS), -2.2, -10.9)]
        for outfit, cold, hot in jos3:
            got = degrees.limits(self.table, degrees.thickness(self.table, outfit))
            self.assertAlmostEqual(got[0], cold, delta=1, msg=str(list(outfit.items)))
            self.assertAlmostEqual(got[1], hot, delta=1.1, msg=str(list(outfit.items)))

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

    def test_words(self):
        self.assertEqual([degrees.words(t) for t in (5, 0, -2)], ["5℃", "0℃", "영하 2℃"])

    def test_span_is_written_like_a_label(self):
        self.assertEqual(degrees.span(self.table, self.worn_on_the_19th()), "1℃~7℃")
        self.assertEqual(degrees.span(self.table, self.worn_on_the_19th(mid=DENIM)), "영하 3℃~1℃")

    def test_span_without_a_comfortable_middle_only_says_how_cold(self):
        """겹이 몸통에 몰려 다리가 시린 기온에 이미 몸통은 더운 옷차림."""
        o = self.worn_on_the_19th(mid=DENIM, inner=SHIRT)
        cold, hot = self.numbers(o)
        self.assertLess(hot - cold, 2)
        self.assertEqual(degrees.span(self.table, o), "영하 4℃까지")


class ComfortTest(DegreesTest):
    """옷 하나만 볼 때 붙는 "쾌적 6℃": 셔츠 한 장과 바지에 그 옷을 입었을 때 쾌적한 기온의 가운데."""

    def comfort(self, item_id):
        return degrees.comfort(self.table, self.by_id[item_id])

    def test_it_is_the_middle_of_what_that_plain_outfit_says(self):
        for item_id, outfit in ((MOLESKIN, self.outfit(outer=MOLESKIN, top=SHIRT, bottom=SLACKS)),
                                (RIB_KNIT, self.outfit(top=RIB_KNIT, bottom=SLACKS)), (SLACKS, self.outfit(top=SHIRT, bottom=SLACKS))):
            cold, hot = self.numbers(outfit)
            self.assertAlmostEqual(self.comfort(item_id), (cold + hot) / 2, delta=1, msg=item_id)

    def test_warmer_clothes_are_for_colder_days(self):
        order = [WOOL_COAT, PEACOAT, MOLESKIN, RIB_KNIT, SHIRT]
        self.assertEqual(sorted(order, key=self.comfort), order)
        self.assertEqual(len({self.comfort(i) for i in order}), len(order))


class PlusTest(DegreesTest):
    def test_every_garment_counts_but_a_bag_does_not(self):
        for it in self.closet.items:
            self.assertGreaterEqual(degrees.plus(self.table, it), 1, it["id"])
        self.assertEqual(degrees.plus(self.table, {"slot": "accessory", "category": "bag"}), 0)

    def test_thicker_or_longer_counts_more(self):
        plus = {i: degrees.plus(self.table, self.by_id[i]) for i in (WOOL_COAT, PEACOAT, MOLESKIN, DENIM, RIB_KNIT, SHIRT, MUFFLER)}
        self.assertEqual(sorted(plus, key=plus.get, reverse=True), list(plus))

    def test_new_kind_of_garment_falls_back_to_its_place_and_warmth(self):
        new = {"slot": "outer", "category": "처음 보는 종류"}
        self.assertLess(degrees.plus(self.table, dict(new, warmth=2)), degrees.plus(self.table, dict(new, warmth=5)))

    def test_thin_version_of_a_thick_kind_is_never_less_than_nothing(self):
        """다운은 보온도 한 단계의 두께 차이가 커서, 얇은 것을 등록해도 두께가 0 아래로 내려가면 안 됩니다."""
        shirt = self.outfit(top=SHIRT, bottom=SLACKS)
        for warmth in (1, 2, 3):
            thin = Outfit(items={**shirt.items, "outer": dict(self.by_id[INNER_DOWN], warmth=warmth)})
            self.assertGreater(degrees.thickness(self.table, thin)["torso"], degrees.thickness(self.table, shirt)["torso"])

    def test_every_worn_garment_shows_at_least_one_degree(self):
        """머플러의 몫은 0.5℃ 안팎이라, 반올림에 따라 어떤 조합에서는 숫자가 사라지고 어떤 조합에서는 +1℃로 보였습니다."""
        for more in ({}, dict(inner=SHIRT), dict(mid=DENIM), dict(mid=INNER_DOWN), dict(mid=DENIM, inner=SHIRT)):
            shares = degrees.shares(self.table, self.worn_on_the_19th(**more))
            self.assertGreaterEqual(min(shares.values()), 1, shares)
        bag = Outfit(items={**self.outfit(top=SHIRT, bottom=SLACKS).items, "accessory": {"slot": "accessory", "category": "bag"}})
        self.assertEqual(degrees.shares(self.table, bag)["accessory"], 0)                    # 몸을 덮지 않는 것은 숫자가 없음

    def test_same_garment_counts_less_under_and_over_other_layers(self):
        """사용자 12-23: "이게 단순 합산은 아닐거같아"."""
        shares = degrees.shares(self.table, self.worn_on_the_19th(mid=DENIM))
        self.assertEqual(set(shares), {"outer", "mid", "top", "bottom", "accessory"})
        self.assertEqual(shares["mid"], 4)                       # 데님을 벗으면 영하 3℃ → 1℃
        self.assertGreater(degrees.plus(self.table, self.by_id[DENIM]), shares["mid"])


class AdviceTest(DegreesTest):
    """그날 아침·저녁 기온에 안 맞을 때 무엇을 더하거나 빼면 되는지 한 줄."""

    def test_silent_when_it_fits_or_misses_by_one_degree(self):
        o = self.worn_on_the_19th()                               # 1℃~7℃
        self.assertEqual(self.advice(o), "")
        self.assertEqual(self.advice(o, ("아침", 0), ("저녁", 8)), "")
        self.assertEqual(self.advice(self.worn_on_the_19th(mid=DENIM), ("아침", -2), ("저녁", -1)), "")

    def test_too_cold_adds_the_smallest_thing_that_is_enough(self):
        o = self.worn_on_the_19th()
        self.assertEqual(self.advice(o, ("아침", -1), ("저녁", 2)),
                         "아침 영하 1℃에는 2℃ 모자라요. 니트 안에 셔츠를 더하면 영하 1℃~3℃예요.")
        self.assertEqual(self.advice(o, ("아침", -2), ("저녁", -4)),
                         "저녁 영하 4℃에는 5℃ 모자라요. 내복 바지를 더하면 영하 4℃~7℃예요.")

    def test_too_cold_does_not_add_what_would_be_too_hot_later(self):
        """데님 자켓 위에 셔츠까지 겹치면 저녁에 몸통이 더워서, 다리를 덮는 쪽을 권합니다."""
        line = self.advice(self.worn_on_the_19th(mid=DENIM), ("아침", -5), ("저녁", 0))
        self.assertIn("내복 바지를 더하면", line)
        self.assertNotIn("셔츠를", line)

    def test_too_hot_takes_a_layer_off(self):
        self.assertEqual(self.advice(self.worn_on_the_19th(mid=DENIM), ("아침", 1), ("저녁", 5)),
                         "저녁 5℃에는 더워요. 인디고 데님 오버사이즈 셔츠 자켓을 빼면 1℃~7℃예요.")
        self.assertEqual(self.advice(self.worn_on_the_19th(inner=SHIRT), ("저녁", 6)),
                         "저녁 6℃에는 더워요. 안에 받친 셔츠를 빼면 1℃~7℃예요.")

    def test_says_nothing_about_heat_when_there_is_nothing_to_take_off(self):
        """여름엔 셔츠 한 장도 걸으면 덥습니다. 벗을 것이 없는 옷차림마다 덥다고 적어도 쓸모가 없습니다."""
        self.assertEqual(self.advice(self.outfit(top=SHIRT, bottom=SLACKS), ("아침", 24), ("저녁", 27)), "")

    def test_too_hot_even_after_taking_off_still_names_it(self):
        o = self.outfit(outer=DENIM, top=SHIRT, bottom=SLACKS)
        self.assertEqual(self.advice(o, ("아침", 14), ("저녁", 21)),
                         "저녁 21℃에는 더워요. 인디고 데님 오버사이즈 셔츠 자켓을 빼면 9℃~19℃예요.")

    def test_cold_legs_and_hot_chest_at_once(self):
        o = self.worn_on_the_19th(mid=DENIM, inner=SHIRT)         # 영하 4℃까지, 영하 4℃부터 더움
        line = self.advice(o, ("아침", -7), ("저녁", -1))
        self.assertTrue(line.startswith("아침 영하 7℃에는 3℃ 모자라고, 저녁 영하 1℃에는 더워요. "), line)
        self.assertIn("빼고 내복 바지를 더하면", line)

    def test_everything_together_may_still_not_be_enough(self):
        self.assertEqual(self.advice(self.worn_on_the_19th(), ("아침", -13)),
                         "아침 영하 13℃에는 14℃ 모자라요. 니트 안에 셔츠, 내복 바지를 더해도 영하 5℃까지예요.")

    def test_layer_that_fits_under_the_coat_is_named(self):
        coat = self.outfit(outer=WOOL_COAT, top=RIB_KNIT, bottom=SLACKS, accessory=MUFFLER)
        self.assertIn(self.by_id[INNER_DOWN]["name"], self.advice(coat, ("아침", -13)))
        self.assertNotIn(self.by_id[INNER_DOWN]["name"], self.advice(self.worn_on_the_19th(), ("아침", -13)))   # 짧은 자켓 밖으로 나옴

    def test_nothing_already_worn_is_suggested_again(self):
        full = self.outfit(outer=WOOL_COAT, mid=INNER_DOWN, top=RIB_KNIT, inner=SHIRT, bottom=SLACKS, accessory=MUFFLER)
        line = self.advice(full, ("아침", -20))
        self.assertIn("내복 바지를 더해도", line)
        for word in ("머플러", "셔츠", self.by_id[INNER_DOWN]["name"]):
            self.assertNotIn(word, line)

    def test_no_shirt_under_a_knit_that_already_has_a_cardigan_or_blazer_over_it(self):
        o = self.outfit(outer=WOOL_COAT, mid="outer-034", top=RIB_KNIT, bottom=SLACKS)            # 소매가 네 겹
        line = self.advice(o, ("아침", -20))
        self.assertNotIn("셔츠", line)
        self.assertIn("머플러", line)

    def test_mild_day_gets_a_light_outer_not_long_johns(self):
        o = self.outfit(top=SHIRT, bottom=SLACKS)
        line = self.advice(o, ("아침", 5), ("저녁", 9))
        self.assertIn("가벼운 겉옷을 더하면", line)
        self.assertNotIn("내복", line)

    def test_only_clothes_that_fit_now(self):
        closet = data.real_only(data.load())
        for it in closet.items:
            if it["id"] == INNER_DOWN or it["category"] == "shirt":
                it["fits_now"] = "too_small"
        coat = self.outfit(outer=WOOL_COAT, top=RIB_KNIT, bottom=SLACKS, accessory=MUFFLER)
        line = degrees.advice(closet, self.table, coat, [("아침", -15)])
        self.assertNotIn(self.by_id[INNER_DOWN]["name"], line)
        self.assertNotIn("안에 셔츠", line)


if __name__ == "__main__":
    unittest.main()
