"""실행: python3 -m unittest discover tests"""
import unittest
from dataclasses import replace

from closet import data, llm, weather
from closet.recommend import (BULKY_MIDS, CORE_SLOTS, Context, Outfit, can_go_under, can_take_inner, candidates, easy_ok,
                              layered_warmth, mood_relation, pick_varied, recommend, score_color,
                              score_fabric, score_fit, score_formality, score_outfit, target_warmth, tuck_style,
                              upper_units, warmth_gap, warmth_range)


class RecommendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.load()
        cls.by_id = {it["id"]: it for it in cls.closet.items}

    def core(self, *ids):
        return [self.by_id[i] for i in ids]

    def test_sample_data_is_valid(self):
        self.assertEqual(data.validate(), [])

    def test_tuck_labels_come_from_labels_module(self):
        from closet import labels, recommend
        self.assertIs(recommend.TUCK_LABELS, labels.TUCK_LABELS)

    def test_label_composition_must_sum_to_100(self):
        self.assertEqual(data._check_label({"composition": {"shell": {"cotton": 65, "wool": 30, "nylon": 5}}}), [])
        self.assertTrue(data._check_label({"composition": {"shell": {"cotton": 60}}}))
        self.assertTrue(data._check_label({"colour": "red"}))

    def test_fabric_merges_weave_defaults_with_item_overrides(self):
        fabrics = self.closet.fabrics
        cord = data.fabric(self.by_id["bottom-038"], fabrics)      # 굵은 골 코듀로이
        self.assertEqual((cord["surface"], cord["scale"], cord["weight"]), ("napped", "bold", 3))
        oxford = data.fabric(self.by_id["top-033"], fabrics)       # 조직 크기는 사전 기본값
        self.assertEqual((oxford["surface"], oxford["scale"]), ("textured", "fine"))
        self.assertIsNone(data.fabric({"name": "소재 속성 없는 옷"}, fabrics))

    def test_fabric_is_validated(self):
        weaves = self.closet.fabrics
        self.assertEqual(data._check_fabric({"weave": "oxford", "weight": 2, "guess": ["weave"]}, weaves), [])
        self.assertTrue(data._check_fabric({"weave": "velvet", "weight": 2}, weaves))
        self.assertTrue(data._check_fabric({"weave": "oxford", "weight": 4}, weaves))
        self.assertTrue(data._check_fabric({"weave": "oxford", "weight": 2, "scale": "huge"}, weaves))

    def test_every_real_item_has_fabric(self):
        missing = [it["id"] for it in self.closet.items if it.get("photo") and not it.get("fabric")]
        self.assertEqual(missing, [])

    def with_fits_now(self, **marks):
        """옷 id -> fits_now 값을 메모리에서 덮어쓴 옷장(실제 yaml의 현재 상태에 기대지 않음)."""
        items = [dict(it, fits_now=marks[it["id"]]) if it["id"] in marks else dict(it) for it in self.closet.items]
        return replace(self.closet, items=items)

    def test_too_small_items_are_never_candidates(self):
        small = ["top-033", "bottom-049", "outer-021"]
        closet = self.with_fits_now(**{i: "too_small" for i in small})
        for tpo in closet.tpo:
            for temp in (-5, 6, 14, 22, 28):
                cands = candidates(closet, Context(tpo, temp))
                picked = {it["id"] for items in cands.values() for it in items}
                self.assertFalse(picked & set(small))

    def test_items_on_hold_are_never_candidates(self):
        held = dict(self.by_id["bottom-049"], on_hold="수선 전")
        closet = replace(self.closet, items=[held if it["id"] == "bottom-049" else it for it in self.closet.items])
        for before, after in ((self.closet, False), (closet, True)):
            ids = {it["id"] for it in candidates(before, Context("commute", 6))["bottom"]}
            self.assertEqual("bottom-049" not in ids, after)

    def test_tight_items_stay_candidates(self):
        closet = self.with_fits_now(**{"bottom-049": "tight"})
        cands = candidates(closet, Context("commute", 6))
        self.assertIn("bottom-049", {it["id"] for it in cands["bottom"]})   # 끼지만 입을 수 있음

    def test_unchecked_items_are_treated_like_fitting_items(self):
        base = candidates(self.with_fits_now(**{"bottom-049": None}), Context("commute", 14))
        unchecked_closet = self.with_fits_now(**{"bottom-049": "unchecked"})
        cands = candidates(unchecked_closet, Context("commute", 14))
        self.assertEqual({it["id"] for it in cands["bottom"]}, {it["id"] for it in base["bottom"]})
        self.assertIn("bottom-049", {it["id"] for it in cands["bottom"]})
        ctx = Context("commute", 14)
        ids = ("top-033", "bottom-049", "shoes-002")
        by_id = {it["id"]: it for it in unchecked_closet.items}
        unchecked = score_outfit(unchecked_closet, ctx, Outfit(items={by_id[i]["slot"]: by_id[i] for i in ids}))
        loose_items = {it["slot"]: dict(it, fits_now=None) for it in self.core(*ids)}
        loose = score_outfit(self.closet, ctx, Outfit(items=loose_items))
        self.assertEqual(unchecked.total, loose.total)                   # 감점 없음
        self.assertNotIn("fits_now", unchecked.reasons)

    def test_tight_item_lowers_total(self):
        ctx = Context("commute", 14)
        ids = ("top-033", "bottom-049", "shoes-002")
        tight_items = {it["slot"]: dict(it, fits_now="tight") if it["id"] == "bottom-049" else dict(it, fits_now=None)
                       for it in self.core(*ids)}
        tight = score_outfit(self.closet, ctx, Outfit(items=tight_items))
        loose_items = {it["slot"]: dict(it, fits_now=None) for it in self.core(*ids)}
        loose = score_outfit(self.closet, ctx, Outfit(items=loose_items))
        self.assertAlmostEqual(loose.total - tight.total, self.closet.scoring["tight_penalty"], places=3)
        self.assertIn(tight_items["bottom"]["name"], tight.reasons["fits_now"])
        self.assertNotIn("fits_now", loose.reasons)

    def test_moods_inherit_from_brand_unless_overridden(self):
        self.assertEqual(self.by_id["top-002"]["moods"], ["minimal"])            # 유니클로
        self.assertEqual(self.by_id["top-016"]["moods"], ["classic", "minimal"])  # 덮어쓰기
        self.assertEqual(self.by_id["acc-001"]["moods"], ["minimal"])            # 브랜드 없음

    def test_shape_defaults_by_category(self):
        knit = next(it for it in self.closet.items if it["category"] == "knit" and not it.get("shape"))
        self.assertEqual(data.shape(knit)["hem"], "rib")
        self.assertEqual(data.shape(self.by_id["bottom-018"])["waist"], "elastic")   # ymc 알바
        self.assertEqual(data.shape(self.by_id["top-023"])["length"], "long")        # 사진으로 정한 값
        self.assertTrue(data._check_shape({"slot": "top", "shape": {"rise": "high"}}, {}))
        self.assertTrue(data._check_shape({"id": "a", "slot": "outer", "setup_with": "b"}, {"b": {"id": "b"}}))
        self.assertEqual(data.shape(knit)["neck"], "crew")
        self.assertEqual(data.shape(self.by_id["top-055"])["neck"], "turtle")
        self.assertTrue(data.is_mid(self.by_id["outer-013"]))                         # 이너 다운은 옷에 적어 둠
        self.assertTrue(data.is_mid(self.by_id["outer-033"]))                         # 베스트는 카테고리 기본값
        self.assertFalse(data.is_mid(self.by_id["outer-021"]))
        self.assertTrue(data._check_shape({"slot": "top", "mid": True}, {}))

    def test_tuck_style(self):
        t = lambda top, bottom, outer=None: tuck_style(*(self.by_id[i] if i else None for i in (top, bottom, outer)))[0]
        self.assertEqual(t("top-051", "bottom-045"), "untucked")              # 스웨트셔츠 립 밑단
        self.assertEqual(t("top-036", "bottom-045"), "untucked")              # 하프집 오버셔츠
        self.assertEqual(t("top-033", "bottom-018"), "untucked")              # 밴딩 알바 팬츠
        self.assertEqual(t("top-029", "bottom-018"), "tucked")                # 긴 셔츠는 넣입 전용(밴딩 바지와는 점수에서 감점)
        self.assertEqual(t("top-033", "bottom-028", "outer-034"), "tucked")   # 셋업
        self.assertEqual(t("top-033", "bottom-045"), "tucked")                # 투턱 하이웨이스트
        self.assertEqual(t("top-029", "bottom-033", "outer-017"), "tucked")   # 크롭 트러커 + 긴 셔츠
        self.assertEqual(t("top-029", "bottom-033"), "tucked")                # 긴 셔츠는 빼입지 않음
        self.assertEqual(t("top-033", "bottom-033"), "untucked")              # 반넣입은 쓰지 않음
        prefer = dict(self.by_id["top-024"], tuck="prefer")                   # 착용 체크: 넣어서만 입는 셔츠
        self.assertEqual(tuck_style(prefer, self.by_id["bottom-033"])[0], "tucked")
        loose = {k: v for k, v in self.by_id["top-024"].items() if k != "tuck"}
        self.assertEqual(tuck_style(loose, self.by_id["bottom-033"])[0], "untucked")   # 오버핏
        self.assertEqual(t("top-033", "bottom-033", "outer-039"), "untucked") # 베스트는 무시

    def test_target_warmth(self):
        for temp, want in [(30, 1), (25, 1.5), (20, 2), (16, 2.5), (12, 3), (8, 4), (5, 4.5), (4, 5), (-3, 5), (-9, 5)]:
            self.assertEqual(target_warmth(self.closet, temp), want, temp)

    def test_tpo_filter_excludes_sweats_everywhere(self):
        for tpo in self.closet.tpo:
            for temp in (0, 12, 28):
                ids = {it["id"] for items in candidates(self.closet, Context(tpo, temp)).values()
                       for it in items}
                self.assertNotIn("bottom-006", ids)   # 스웨트팬츠 (격식 1)
                self.assertNotIn("top-009", ids)      # 후디 (격식 1)

    def test_rain_excludes_suede(self):
        dry = candidates(self.closet, Context("commute", 12))["shoes"]
        wet = candidates(self.closet, Context("commute", 12, rain=True))["shoes"]
        self.assertTrue(any(it["material"] == "suede" for it in dry))
        self.assertFalse(any(it["material"] == "suede" for it in wet))

    def test_outer_follows_temperature(self):
        for o in recommend(self.closet, Context("commute", 0), n=5):
            self.assertIn("outer", o.items)
        for o in recommend(self.closet, Context("commute", 30), n=5):
            self.assertNotIn("outer", o.items)

    def test_every_tpo_and_season_gets_outfits(self):
        for tpo, spec in self.closet.tpo.items():
            lo, hi = spec["formality"]
            for temp in (-5, 5, 14, 21, 30):
                outfits = recommend(self.closet, Context(tpo, temp), n=3)
                self.assertEqual(len(outfits), 3, (tpo, temp))
                self.assertEqual(outfits, sorted(outfits, key=lambda o: (o.weather_gap, -o.total)))
                self.assertNotIn("weather", outfits[0].scores)
                for o in outfits:
                    self.assertTrue(0 <= o.total <= 1)
                    for it in o.items.values():
                        self.assertTrue(lo <= it["formality"] <= hi, (tpo, temp, it["id"]))

    def test_weather_comes_before_balance(self):
        # 기온에 딱 맞는 조합이 충분하면, 덜 맞는 조합은 점수가 높아도 나오지 않습니다.
        for temp in (-5, 5, 14, 21, 30):
            for o in recommend(self.closet, Context("commute", temp), n=5):
                self.assertEqual(o.weather_gap, 0, temp)

    def test_layers_add_warmth_only_when_thick(self):
        c = self.closet
        self.assertEqual(layered_warmth(c, [4, 2]), 4)        # 코트 안 얇은 셔츠는 그대로
        self.assertEqual(layered_warmth(c, [4, 3]), 5)        # 도톰한 옷이 한 겹 더 있으면 한 단계 위
        self.assertEqual(layered_warmth(c, [3, 3, 3]), 5)
        self.assertEqual(layered_warmth(c, [2, 2]), 2)        # 얇은 옷끼리는 안 오름
        self.assertEqual(layered_warmth(c, [5, 4, 3]), 7)     # 5에서 자르지 않음: 코트+니트(6)보다 한 겹 더 두꺼움
        self.assertEqual(layered_warmth(c, [4, 2, 3], mid=2), 5.5)   # 아우터 안 얇은 겉옷도 반 단계

    def test_hard_jacket_only_with_plain_tops_and_roomy_bottoms(self):
        boucle = self.by_id["outer-028"]
        self.assertTrue(boucle["easy_only"])
        half_zip, denim = self.by_id["top-037"], self.by_id["bottom-037"]   # 12-11 실착: 어색했던 조합
        self.assertFalse(easy_ok(boucle, None, half_zip, denim))
        self.assertTrue(easy_ok(None, None, half_zip, denim))              # 다른 아우터에는 제한 없음
        for temp in (8, 5, 2, -1):
            for o in recommend(data.real_only(self.closet), Context("social", temp), 20):
                if any(it["id"] == "outer-028" for it in o.core):
                    top, bottom = o.items["top"], o.items["bottom"]
                    self.assertEqual(top["pattern"], "solid")
                    self.assertNotEqual(data.shape(top)["neck"], "half_zip")
                    self.assertIn(bottom["fit"], ("relaxed", "oversized"))

    def test_inner_down_is_never_the_outermost_layer(self):
        self.assertTrue(self.by_id["outer-013"]["mid_only"])
        for tpo in self.closet.tpo:
            for temp in (12, 8, 5, 2, -8):
                for units in upper_units(self.closet, Context(tpo, temp)).values():
                    self.assertFalse(any(o and o["id"] == "outer-013" for o, m, t, inner in units), (tpo, temp))
        self.assertTrue(any(m and m["id"] == "outer-013"
                            for units in upper_units(self.closet, Context("commute", 2)).values()
                            for o, m, t, inner in units))

    def test_layered_outfits_are_not_warmer_than_plain_ones(self):
        c = self.closet
        self.assertEqual(warmth_range(c, 5), (4, 6))          # 초겨울: 코트+니트(6)까지
        self.assertEqual(warmth_range(c, 5, layered=True), (4, 5))   # 받쳐 입은 코디는 목표까지만
        self.assertEqual(warmth_range(c, 2, layered=True), (6, 6))   # 3℃ 아래: 받쳐 입어도 6부터
        self.assertEqual(warmth_range(c, -2), (6, 6))         # 영하: 코트·다운+니트(6)부터
        self.assertEqual(warmth_range(c, -2, layered=True), (6, 6))
        self.assertEqual(warmth_gap(c, 6, 5), 0)
        self.assertEqual(warmth_gap(c, 6, 5, layered=True), 1)       # 5℃에 코트+블레이저+셔츠(6)는 더움
        for temp in (8, 5, 2, -8):
            plain, mids = [], []
            for o, m, t, inner in upper_units(c, Context("commute", temp)).get(0, []):
                layers = [x["warmth"] for x in (o, m) if x] + [min(5, t["warmth"] + inner)]
                (mids if m else plain).append(layered_warmth(c, layers, m["warmth"] if m else None))
            self.assertTrue(plain and mids, temp)
            self.assertLessEqual(max(mids), max(plain), temp)
            if temp >= 3:    # 3℃ 아래는 한 벌씩 입어도 니트 안 셔츠(5)까지 맞아서 평균은 비교하지 않음(받쳐 입은 코디는 6)
                self.assertLessEqual(sum(mids) / len(mids), sum(plain) / len(plain) + 0.05, temp)

    def test_shirt_goes_under_knit_but_not_turtleneck(self):
        shirt, long_shirt = self.by_id["top-033"], dict(self.by_id["top-033"], tuck="never")
        self.assertTrue(can_take_inner(self.by_id["top-057"], shirt))        # 크루넥 니트
        self.assertTrue(can_take_inner(self.by_id["top-061"], shirt))        # 브이넥
        self.assertFalse(can_take_inner(self.by_id["top-055"], shirt))       # 터틀넥 안에는 안 받침
        self.assertFalse(can_take_inner(self.by_id["top-057"], long_shirt))  # 빼서만 입는 셔츠는 밑단이 나옴
        self.assertFalse(can_take_inner(shirt, shirt))                       # 셔츠 안에 셔츠는 아님

    def test_what_goes_under_an_outer(self):
        c, by = self.closet, self.by_id
        coat, chore, bomber = by["outer-021"], by["outer-011"], by["outer-029"]
        down, vest, blazer = by["outer-013"], by["outer-033"], by["outer-041"]
        self.assertTrue(can_go_under(c, chore, down))        # 자켓 안 이너 다운
        self.assertTrue(can_go_under(c, coat, vest))
        self.assertTrue(can_go_under(c, coat, blazer))       # 블레이저는 코트 안에만
        self.assertFalse(can_go_under(c, chore, blazer))
        self.assertFalse(can_go_under(c, bomber, down))      # 짧은 겉옷 아래로 밑단이 나옴
        self.assertFalse(can_go_under(c, down, vest))        # 받쳐 입는 옷끼리는 안 겹침
        self.assertFalse(can_go_under(c, coat, chore))       # 일반 자켓은 받쳐 입는 옷이 아님

    def test_freezing_weather_uses_layers(self):
        outfits = recommend(self.closet, Context("commute", -3), n=10)
        self.assertEqual([o.weather_gap for o in outfits], [0] * 10)
        self.assertTrue(any("mid" in o.items for o in outfits))
        self.assertTrue(any("inner" in o.items for o in outfits))
        for o in outfits:
            if "mid" in o.items:
                self.assertTrue(can_go_under(self.closet, o.items["outer"], o.items["mid"]))
            if "inner" in o.items:
                self.assertTrue(can_take_inner(o.items["top"], o.items["inner"]))
                self.assertNotIn(o.items["inner"]["id"], [it["id"] for it in o.core])
            self.assertFalse(o.items["outer"]["category"] == "vest")   # 추운 날 베스트만 걸치지 않음
            self.assertEqual("layer" in o.reasons, "mid" in o.items or "inner" in o.items)

    def test_layering_can_be_turned_off(self):
        saved = self.closet.scoring["layering"]
        self.closet.scoring["layering"] = {}
        try:
            for o in recommend(self.closet, Context("commute", -3), n=5):
                self.assertNotIn("mid", o.items)
                self.assertNotIn("inner", o.items)
        finally:
            self.closet.scoring["layering"] = saved

    def test_similar_outfits_spread_clothes(self):
        def outfit(total, outer, top, bottom):
            return Outfit(total=total, items={"outer": {"id": outer, "slot": "outer"},
                                              "top": {"id": top, "slot": "top"},
                                              "bottom": {"id": bottom, "slot": "bottom"}})
        a = outfit(1.0, "o1", "t1", "b1")
        b = outfit(0.99, "o1", "t1", "b2")      # a와 한 벌만 다름
        c = outfit(0.98, "o1", "t2", "b2")      # a와 아우터가 겹침
        d = outfit(0.95, "o2", "t3", "b3")      # 겹치는 옷 없음
        e = outfit(0.80, "o3", "t4", "b4")      # 점수 차이가 큼
        ranked = [a, b, c, d, e]
        self.assertEqual(pick_varied(ranked, 2), [a, c])                      # 여유 폭이 없으면 점수순
        self.assertEqual(pick_varied(ranked, 2, margin=0.08), [a, d])         # 비슷하면 안 겹치는 쪽
        self.assertEqual(pick_varied(ranked, 4, margin=0.08), [a, c, d, e])   # 모자라면 점수순으로 채움
        self.assertEqual(pick_varied(ranked, 1, margin=0.08, avoid=["o1", "t1", "b1"]), [d])   # 입은 옷은 뒤로

    def test_results_differ_by_at_least_two_items(self):
        outfits = recommend(self.closet, Context("commute", 8), n=3)
        for i, a in enumerate(outfits):
            for b in outfits[i + 1:]:
                shared = {it["id"] for it in a.core} & {it["id"] for it in b.core}
                self.assertLess(len(shared), max(len(a.core), len(b.core)) - 1)

    def test_color_prefers_one_accent_over_many(self):
        calm, _ = score_color(self.closet, self.core("top-003", "bottom-001", "shoes-002"))
        busy, _ = score_color(self.closet, self.core("top-013", "bottom-007", "shoes-002", "outer-003"))
        self.assertGreater(calm, busy)   # 블루 하나 vs 버건디+카키+스카이블루

    def test_hidden_lining_is_not_an_accent_colour(self):
        jacket = self.by_id["outer-031"]                     # 블랙 몰스킨 자켓, 레드 타탄 안감
        self.assertTrue(jacket["color"]["secondary_hidden"])
        plain = self.core("top-001", "bottom-001")            # 화이트 셔츠, 차콜 슬랙스
        self.assertTrue(all(self.closet.colors[it["color"]["primary"]]["neutral"] for it in plain))
        _, why = score_color(self.closet, plain + [jacket])
        self.assertIn("기본색으로만", why)                    # 안감은 겉에서 안 보이므로 포인트 색이 아님
        shown = dict(jacket, color={k: v for k, v in jacket["color"].items() if k != "secondary_hidden"})
        _, why = score_color(self.closet, plain + [shown])
        self.assertIn("포인트 색 하나", why)                  # 겉에 보이는 배색이면 포인트 색

    def test_sample_shoes_are_added_but_not_scored(self):
        ctx = Context("commute", 14)
        for o in recommend(self.closet, ctx, n=3):
            self.assertIn("shoes", o.items)                  # 신발은 붙이지만
            self.assertNotIn("shoes", [it["slot"] for it in o.core])   # 점수에는 넣지 않음
            again = score_outfit(self.closet, ctx, Outfit(items=dict(o.items), needs_inner=o.needs_inner,
                                                          loose=o.loose))
            self.assertEqual(again.total, o.total)
        saved = self.closet.scoring.get("score_sample_shoes")
        self.closet.scoring["score_sample_shoes"] = True      # 켜면 예전처럼 신발도 점수에 들어감
        try:
            for o in recommend(self.closet, ctx, n=3):
                self.assertIn("shoes", [it["slot"] for it in o.core])
        finally:
            self.closet.scoring["score_sample_shoes"] = saved

    def test_closet_without_any_shoes_still_gets_outfits(self):
        real = data.real_only(self.closet)
        self.assertFalse([it for it in real.items if it["slot"] == "shoes"])
        for tpo in real.tpo:
            for temp in (-5, 8, 14, 24):
                outfits = recommend(real, Context(tpo, temp), n=5)
                self.assertEqual(len(outfits), 5, (tpo, temp))
                for o in outfits:
                    self.assertNotIn("shoes", o.items)
                    self.assertEqual(o.loose, ())
                    self.assertTrue(all(it.get("photo") for it in o.items.values()))

    def test_pattern_clash_lowers_color(self):
        solid, _ = score_color(self.closet, self.core("top-016", "bottom-002", "shoes-002"))
        clash, _ = score_color(self.closet, self.core("top-003", "bottom-002", "shoes-002")
                               + [dict(self.by_id["outer-005"], pattern="check")])
        self.assertGreater(solid, clash)

    def test_formality_prefers_consistent_levels(self):
        score = lambda *ids: score_formality(self.closet, self.core(*ids), "commute")[0]
        even = score("top-033", "bottom-038")                       # 전부 격식 3
        dress_down = score("top-001", "bottom-004")                 # 옥스퍼드 셔츠(4)에 워싱 데님(2)
        dressy_bottom = score("top-005", "bottom-001")              # 무지 티셔츠(2)에 울 슬랙스(4)
        self.assertGreater(even, dressy_bottom)
        self.assertGreater(dress_down, dressy_bottom)               # 윗옷이 단정한 쪽으로 섞는 것은 덜 깎음
        cfg = self.closet.scoring["formality"]
        self.assertLessEqual(0.2 * 0.7 * (1 - cfg["dressy_bottom"]), self.closet.scoring["variety_margin"])  # 슬랙스+캐주얼도 묶음에 듦
        tailored, why = score_formality(self.closet, self.core("outer-034", "top-052", "bottom-028"), "commute")
        self.assertIn("윗옷과 바지가 함께 단정", why)                 # 네이비 울 셋업(4) 안에 페어아일 니트(2): 바지만 단정한 게 아님
        only_bottom, why = score_formality(self.closet, self.core("outer-017", "top-052", "bottom-028"), "commute")
        self.assertIn("바지만 단정", why)                            # 데님 자켓(2) + 니트(2) + 울 슬랙스(4)
        self.assertGreater(tailored, only_bottom)

    def test_fit_prefers_balance(self):
        balanced, _ = score_fit(self.core("top-003", "bottom-001"))   # relaxed + regular
        all_slim, _ = score_fit([self.by_id["top-007"], self.by_id["bottom-009"]])
        self.assertGreater(balanced, all_slim)
        tight_outer, _ = score_fit(self.core("top-004", "bottom-002", "outer-005"))  # 오버 맨투맨 + 블레이저
        no_outer, _ = score_fit(self.core("top-004", "bottom-002"))
        self.assertGreater(no_outer, tight_outer)

    def test_all_neutral_scores_like_one_accent(self):
        neutral, _ = score_color(self.closet, self.core("top-001", "bottom-001"))     # 화이트, 차콜
        accent, _ = score_color(self.closet, self.core("top-016", "bottom-001"))      # 스카이블루, 차콜
        self.assertEqual(neutral, accent)

    def test_relaxed_top_and_bottom_is_not_penalised(self):
        cfg = self.closet.scoring["fit"]
        both, _ = score_fit(self.core("top-029", "bottom-033"), cfg=cfg)      # 릴랙스드 셔츠 + 릴랙스드 데님
        mixed, _ = score_fit(self.core("top-033", "bottom-033"), cfg=cfg)     # 레귤러 셔츠 + 릴랙스드 데님
        self.assertEqual(both, mixed)

    def test_proportion_uses_length_rise_and_tuck(self):
        cfg = self.closet.scoring["fit"]
        fit = lambda top, bottom: score_fit(self.core(top, bottom), tuck_style(*self.core(top, bottom))[0], cfg)[0]
        self.assertGreater(fit("top-029", "bottom-033"), fit("top-029", "bottom-018"))   # 긴 셔츠: 벨트 허리 > 밴딩 허리
        self.assertGreater(fit("top-033", "bottom-045"), fit("top-033", "bottom-033"))   # 넣입 + 하이웨이스트
        loose = dict(self.by_id["top-029"], fit="oversized")                              # 긴 오버핏 셔츠는 빼입
        self.assertEqual(tuck_style(loose, self.by_id["bottom-033"])[0], "untucked")
        self.assertIn("긴 상의를 빼입", score_fit([loose, self.by_id["bottom-033"]], "untucked", cfg)[1])
        knit = self.by_id["top-052"]                                                      # 립 밑단 니트는 길어도 깎지 않음
        long_knit = dict(knit, shape=dict(knit.get("shape") or {}, length="long"))
        self.assertEqual(score_fit([long_knit, self.by_id["bottom-033"]], "untucked", cfg),
                         score_fit([knit, self.by_id["bottom-033"]], "untucked", cfg))

    def test_fabric_rewards_mixed_texture_and_flags_same_cloth(self):
        fab = lambda *ids: score_fabric(self.closet, self.core(*ids))
        uniform, why = fab("outer-031", "top-033", "bottom-051")      # 블랙 몰스킨 자켓 + 블랙 몰스킨 바지
        self.assertIn("셋업이 아닌데", why)
        setup, _ = fab("outer-034", "top-033", "bottom-028")          # 네이비 울 셋업은 같은 소재가 의도
        mixed, _ = fab("outer-014", "top-058", "bottom-033")          # 보아 + 하이게이지 니트 + 데님: 쌍마다 결이 다름
        denim, why = fab("outer-017", "top-033", "bottom-047")        # 인디고 데님 자켓 + 아이보리 데님
        self.assertIn("같은 소재", why)
        self.assertLess(uniform, denim)
        self.assertLess(denim, setup)
        self.assertLessEqual(setup, mixed)
        self.assertEqual(fab("top-001", "bottom-001")[0], self.closet.scoring["fabric"]["unknown"])   # 샘플 옷
        # 맞닿는 옷끼리 한 쌍씩 봅니다: 아우터만 결이 다르고 위아래가 같은 결이면 만점이 아님
        self.assertEqual(mixed, 1.0)
        partly, why = fab("outer-014", "top-058", "bottom-028")       # 보아 / 하이게이지 니트 / 소모 울: 위아래가 같은 결
        self.assertIn("일부만", why)
        self.assertLess(partly, mixed)
        self.assertEqual(fab("outer-034", "bottom-028")[1], "셋업")   # 셋업 위아래는 대비를 따지지 않음

    def test_early_winter_is_stricter_than_late_autumn(self):
        thin = lambda temp: [b["id"] for b in candidates(self.closet, Context("commute", temp))["bottom"] if b["warmth"] <= 2]
        self.assertTrue(thin(8))                                       # 7~10℃: 얇은 바지도 후보
        self.assertFalse(thin(5))                                      # 3~7℃: 얇은 바지는 빠짐
        for o in recommend(self.closet, Context("commute", 5), n=5):
            self.assertEqual(o.weather_gap, 0)
            if "mid" not in o.items:                                   # 얇은 자켓 한 벌만으로는 안 됨
                self.assertGreaterEqual(o.items["outer"]["warmth"], 4)

    def test_no_four_sleeved_layers(self):
        for temp in (-3, 5):
            for o in recommend(self.closet, Context("commute", temp), n=10):
                if "inner" in o.items and "mid" in o.items:
                    self.assertNotIn(o.items["mid"]["category"], BULKY_MIDS)

    def test_mood_relation(self):
        c = self.closet
        self.assertEqual(mood_relation(c, ["minimal"], ["minimal", "classic"]), 1.0)
        self.assertEqual(mood_relation(c, ["workwear"], ["amekaji"]), 0.75)
        self.assertEqual(mood_relation(c, ["workwear"], ["minimal"]), 0.5)
        self.assertEqual(mood_relation(c, ["techwear"], ["classic"]), 0.0)

    def test_llm_prompt_lists_every_candidate(self):
        ctx = Context("date", 8)
        outfits = recommend(self.closet, ctx, n=2)
        prompt = llm.build_prompt(self.closet, ctx, outfits)
        for o in outfits:
            for slot in CORE_SLOTS:
                self.assertIn(o.items[slot]["name"], prompt)


if __name__ == "__main__":
    unittest.main()


class SubZeroTest(unittest.TestCase):
    """12-19 사용자 피드백: 평균 체감 -2℃(최저 -6℃)에 몰스킨 자켓+골지 니트(윗몸 5)가 너무 추웠음."""

    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.by_id = {it["id"]: it for it in cls.closet.items}

    def test_jacket_and_knit_is_too_cold_below_zero(self):
        c, b = self.closet, self.by_id
        upper = layered_warmth(c, [b["outer-031"]["warmth"], b["top-053"]["warmth"]])
        self.assertEqual(warmth_gap(c, upper, -2), 1)
        self.assertEqual(warmth_gap(c, upper, 2), 1)          # 12-21: 3℃ 아래면 영상이어도 같음
        self.assertEqual(warmth_gap(c, upper, 5), 0)          # 3℃ 위(초겨울)는 예전처럼 맞음
        self.assertEqual(warmth_gap(c, upper, -2, inner=True), 0)   # 니트 안에 셔츠를 받쳐 입으면 맞음
        knit_shirt = min(5, self.by_id["top-053"]["warmth"] + 1)
        self.assertEqual(warmth_gap(c, layered_warmth(c, [self.by_id["outer-031"]["warmth"], knit_shirt]), -2, inner=True), 0)

    def test_below_zero_outfits_are_warm_enough(self):
        c = self.closet
        for tpo in c.tpo:
            recs = recommend(c, Context(tpo, -2.1), n=5)
            self.assertEqual(len(recs), 5, tpo)
            for r in recs:
                self.assertEqual(r.weather_gap, 0, tpo)
                thin = r.items["outer"]["warmth"] <= 4 and "mid" not in r.items and r.items["top"]["warmth"] <= 3
                self.assertFalse(thin and not r.needs_inner, tpo)    # 자켓+니트만은 안 됨, 셔츠를 받치면 됨
                self.assertGreaterEqual(r.items["top"]["warmth"] + r.needs_inner, 3, tpo)   # 셔츠 한 장만은 안 됨

    def test_above_zero_is_unchanged(self):
        c = self.closet
        for temp in (8, 5):
            self.assertEqual(warmth_range(c, temp)[0], 4)
        self.assertEqual(warmth_range(c, 4), (5, 6))          # 3~5℃: 자켓+니트부터, 받쳐 입기는 강제 안 함

    def test_finer_bands(self):
        """12-21 사용자 지시: 날씨 구간을 더 잘게. 구간마다 맞는 두께가 다릅니다."""
        c = self.closet
        for temp in (24, 26.9):                               # 초여름: 겉옷 없음
            units = upper_units(c, Context("commute", temp)).get(0, [])
            self.assertTrue(units, temp)
            self.assertTrue(all(o is None for o, m, t, inner in units), temp)
        self.assertEqual(warmth_range(c, 16), (2, 3))         # 셔츠 한 장도, 셔츠+자켓도
        self.assertEqual(warmth_range(c, 12), (3, 3))
        upper = layered_warmth(c, [4, 4])                     # 자켓 + 니트 안 셔츠
        self.assertEqual(warmth_gap(c, upper, -2, inner=True), 0)
        self.assertEqual(warmth_gap(c, upper, -7, inner=True), 1)   # 한파엔 셔츠를 받쳐도 모자람
        for tpo in c.tpo:
            for temp in (29, 24, 20, 16, 12, 8, 6, 4, 1, -7):
                recs = recommend(c, Context(tpo, temp), n=3)
                self.assertEqual([r.weather_gap for r in recs], [0, 0, 0], (tpo, temp))

