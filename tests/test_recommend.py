"""실행: python3 -m unittest discover tests"""
import unittest

from closet import data, llm, weather
from closet.recommend import (CORE_SLOTS, Context, Outfit, candidates, mood_relation, pick_varied,
                              recommend, score_color, score_fit, score_formality, score_outfit,
                              target_warmth, tuck_style)


class RecommendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.load()
        cls.by_id = {it["id"]: it for it in cls.closet.items}

    def core(self, *ids):
        return [self.by_id[i] for i in ids]

    def test_sample_data_is_valid(self):
        self.assertEqual(data.validate(), [])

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

    def test_too_small_items_are_never_candidates(self):
        small = [it["id"] for it in self.closet.items if it.get("fits_now") == "too_small"]
        self.assertTrue(small)
        for tpo in self.closet.tpo:
            for temp in (-5, 6, 14, 22, 28):
                cands = candidates(self.closet, Context(tpo, temp))
                picked = {it["id"] for items in cands.values() for it in items}
                self.assertFalse(picked & set(small))

    def test_tight_items_stay_candidates(self):
        cands = candidates(self.closet, Context("commute", 6))
        self.assertIn("bottom-049", {it["id"] for it in cands["bottom"]})   # 끼지만 입을 수 있음

    def test_tight_item_lowers_total(self):
        ctx = Context("commute", 14)
        ids = ("top-033", "bottom-049", "shoes-002")                      # bottom-049는 끼는 치노
        tight = score_outfit(self.closet, ctx, Outfit(items={it["slot"]: it for it in self.core(*ids)}))
        loose_items = {it["slot"]: dict(it, fits_now=None) for it in self.core(*ids)}
        loose = score_outfit(self.closet, ctx, Outfit(items=loose_items))
        self.assertAlmostEqual(loose.total - tight.total, self.closet.scoring["tight_penalty"], places=3)
        self.assertIn("베이지 원턱 턴업 치노", tight.reasons["fits_now"])
        self.assertNotIn("fits_now", loose.reasons)

    def test_apply_checks_sets_and_clears(self):
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location(
            "apply_checks", Path(__file__).resolve().parent.parent / "scripts" / "apply_checks.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        text = ("items:\n"
                "  - id: top-900\n    slot: top\n    category: shirt\n    fit: regular\n"
                "    tuck: prefer\n    warmth: 2\n    photo: clothes/x.webp\n\n"
                "  - id: bottom-900\n    slot: bottom\n    category: chino\n    fit: regular\n"
                "    warmth: 2\n    photo: clothes/y.webp\n")
        out, changed = mod.apply({"bottom-900": {"fit": "no"}}, text)
        self.assertEqual(changed, 2)
        self.assertNotIn("tuck: prefer", out)                 # 체크에서 꺼진 넣입 전용은 지움
        self.assertIn("    fit: regular\n    fits_now: too_small\n", out)
        back, _ = mod.apply({"top-900": {"tuck": True}}, out)
        self.assertNotIn("fits_now", back)                    # 다시 맞게 되면 칸을 지움
        self.assertIn("    tuck: prefer\n    warmth: 2\n", back)

    def test_moods_inherit_from_brand_unless_overridden(self):
        self.assertEqual(self.by_id["top-002"]["moods"], ["minimal"])            # 유니클로
        self.assertEqual(self.by_id["top-016"]["moods"], ["classic", "minimal"])  # 덮어쓰기
        self.assertEqual(self.by_id["acc-001"]["moods"], ["minimal"])            # 브랜드 없음

    def test_shape_defaults_by_category(self):
        knit = next(it for it in self.closet.items if it["category"] == "knit")
        self.assertEqual(data.shape(knit)["hem"], "rib")
        self.assertEqual(data.shape(self.by_id["bottom-018"])["waist"], "elastic")   # ymc 알바
        self.assertEqual(data.shape(self.by_id["top-023"])["length"], "long")        # 사진으로 정한 값
        self.assertTrue(data._check_shape({"slot": "top", "shape": {"rise": "high"}}, {}))
        self.assertTrue(data._check_shape({"id": "a", "slot": "outer", "setup_with": "b"}, {"b": {"id": "b"}}))

    def test_tuck_style(self):
        t = lambda top, bottom, outer=None: tuck_style(*(self.by_id[i] if i else None for i in (top, bottom, outer)))[0]
        self.assertEqual(t("top-051", "bottom-045"), "untucked")              # 스웨트셔츠 립 밑단
        self.assertEqual(t("top-036", "bottom-045"), "untucked")              # 하프집 오버셔츠
        self.assertEqual(t("top-029", "bottom-018"), "untucked")              # 밴딩 알바 팬츠
        self.assertEqual(t("top-033", "bottom-028", "outer-034"), "tucked")   # 셋업
        self.assertEqual(t("top-033", "bottom-045"), "tucked")                # 투턱 하이웨이스트
        self.assertEqual(t("top-029", "bottom-033", "outer-017"), "tucked")   # 크롭 트러커 + 긴 셔츠
        self.assertEqual(t("top-029", "bottom-033"), "untucked")              # 반넣입은 쓰지 않음
        self.assertEqual(t("top-024", "bottom-033"), "tucked")                # 착용 체크: 넣어서만 입는 셔츠
        loose = {k: v for k, v in self.by_id["top-024"].items() if k != "tuck"}
        self.assertEqual(tuck_style(loose, self.by_id["bottom-033"])[0], "untucked")   # 오버핏
        self.assertEqual(t("top-033", "bottom-033", "outer-039"), "untucked") # 베스트는 무시

    def test_target_warmth(self):
        for temp, want in [(30, 1), (25, 1), (20, 2), (12, 3), (5, 4), (-3, 5)]:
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

    def test_pattern_clash_lowers_color(self):
        solid, _ = score_color(self.closet, self.core("top-016", "bottom-002", "shoes-002"))
        clash, _ = score_color(self.closet, self.core("top-003", "bottom-002", "shoes-002")
                               + [dict(self.by_id["outer-005"], pattern="check")])
        self.assertGreater(solid, clash)

    def test_formality_prefers_consistent_levels(self):
        even, _ = score_formality(self.closet, self.core("top-001", "bottom-001", "shoes-001"), "commute")
        mixed, _ = score_formality(self.closet, self.core("top-001", "bottom-004", "shoes-008"), "commute")
        self.assertGreater(even, mixed)

    def test_fit_prefers_balance(self):
        balanced, _ = score_fit(self.core("top-003", "bottom-001"))   # relaxed + regular
        all_slim, _ = score_fit([self.by_id["top-007"], self.by_id["bottom-009"]])
        self.assertGreater(balanced, all_slim)
        tight_outer, _ = score_fit(self.core("top-004", "bottom-002", "outer-005"))  # 오버 맨투맨 + 블레이저
        no_outer, _ = score_fit(self.core("top-004", "bottom-002"))
        self.assertGreater(no_outer, tight_outer)

    def test_mood_relation(self):
        c = self.closet
        self.assertEqual(mood_relation(c, ["minimal"], ["minimal", "classic"]), 1.0)
        self.assertEqual(mood_relation(c, ["workwear"], ["amekaji"]), 0.75)
        self.assertEqual(mood_relation(c, ["workwear"], ["minimal"]), 0.5)
        self.assertEqual(mood_relation(c, ["techwear"], ["classic"]), 0.0)

    def test_weather_parse(self):
        payload = {"daily": {"apparent_temperature_max": [12.0], "apparent_temperature_min": [4.0],
                             "precipitation_probability_max": [70]}}
        self.assertEqual(weather.parse(payload), (8.0, True))
        payload["daily"]["precipitation_probability_max"] = [None]
        self.assertEqual(weather.parse(payload), (8.0, False))

    def test_llm_prompt_lists_every_candidate(self):
        ctx = Context("date", 8)
        outfits = recommend(self.closet, ctx, n=2)
        prompt = llm.build_prompt(self.closet, ctx, outfits)
        for o in outfits:
            for slot in CORE_SLOTS:
                self.assertIn(o.items[slot]["name"], prompt)


if __name__ == "__main__":
    unittest.main()
