"""날씨·기온별 코디 프리셋(closet/presets.py, scripts/build_presets.py)과 옷 한 벌 지정."""
import datetime as dt
import importlib.util
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from closet import choose, data, records, weather
from closet import presets as ps
from closet.recommend import Context, band_of, bands, recommend

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("daily_card", ROOT / "scripts" / "daily_card.py")
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)

MON, SAT = dt.date(2026, 12, 7), dt.date(2026, 12, 5)
WX = {"day_feel": 7, "night_feel": 3, "day_rain": 10, "night_rain": 10}
ARGS = ["--date", "2026-12-07", "--day-feel", "7", "--night-feel", "3", "--day-rain", "10", "--night-rain", "10",
        "--no-png"]


class BandTest(unittest.TestCase):
    def setUp(self):
        self.closet = data.real_only(data.load())

    def test_bands_follow_warmth_rows(self):
        self.assertEqual(bands(self.closet), [r["min_temp"] for r in self.closet.scoring["warmth_by_temp"]])
        self.assertEqual([band_of(self.closet, t) for t in (30, 27, 26.9, 22, 18, 14, 10, 9.9, 7, 5, 3, 2.9, -5, -5.1, -20)],
                         [0, 0, 1, 1, 2, 3, 4, 5, 5, 6, 7, 8, 8, 9, 9])

    def test_same_band_gives_the_same_outfits(self):
        """구간 안에서는 기온이 달라도 추천이 같아야 프리셋으로 대신할 수 있습니다."""
        def ids(temp):
            return [sorted(it["id"] for it in o.items.values()) for o in recommend(self.closet, Context("commute", temp), 5)]
        self.assertEqual(ids(5), ids(6.9))
        self.assertEqual(ids(3), ids(4.9))
        self.assertEqual(ids(-5), ids(2.9))
        self.assertEqual(ids(10), ids(13.9))


class MustTest(unittest.TestCase):
    def setUp(self):
        self.closet = data.real_only(data.load())

    def test_every_outfit_contains_the_item(self):
        for must in ("outer-028", "top-053", "bottom-031"):
            got = recommend(self.closet, Context("commute", 5), 3, must=must)
            for o in got:
                self.assertIn(must, [it["id"] for it in o.items.values()])

    def test_item_that_does_not_suit_the_weather_gives_nothing(self):
        coat = next(it for it in self.closet.items if it["slot"] == "outer" and it["warmth"] >= 5)
        self.assertEqual(recommend(self.closet, Context("commute", 30), 3, must=coat["id"]), [])
        self.assertEqual(recommend(self.closet, Context("commute", 5), 3, must="acc-006"), [])


class StoredTest(unittest.TestCase):
    """저장소에 든 data/presets.json."""
    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.presets = ps.load()

    def test_committed_presets_are_fresh(self):
        self.assertIsNotNone(self.presets, "data/presets.json이 없습니다. python3 scripts/build_presets.py")
        self.assertTrue(ps.is_fresh(self.presets, self.closet),
                        "옷장·규칙이 바뀌었습니다. python3 scripts/build_presets.py 로 프리셋을 다시 만들어 주십시오.")

    def test_every_band_and_tpo_has_outfits_of_real_clothes(self):
        ids = {it["id"] for it in self.closet.items}
        for tpo in self.closet.tpo:
            self.assertEqual(len(self.presets["daily"][tpo]), len(bands(self.closet)))
            for recs in self.presets["daily"][tpo]:
                self.assertGreaterEqual(len(recs), 2)
                self.assertEqual(len({ps.key(r) for r in recs}), len(recs))
                for r in recs:
                    self.assertLessEqual(set(r["items"].values()), ids)

    def test_presets_match_a_live_recommendation(self):
        live = recommend(self.closet, Context("commute", 5), ps.DAILY_EACH)
        stored = [ps.key(r) for r in ps.daily(self.presets, self.closet, "commute", 5)]
        for o in live:
            self.assertIn(choose._key(o), stored)

    def test_item_presets_contain_the_item_and_rain_skips_wet_ones(self):
        least = ps.item_min_score(self.closet)
        for item_id, by_band in self.presets["items"].items():
            for recs in by_band.values():
                self.assertLessEqual(len(recs), ps.ITEM_STORED)
                for r in recs:
                    self.assertIn(item_id, r["items"].values())
                    self.assertGreaterEqual(r["score"], least)        # 점수가 기준 이상인 코디만
                    self.assertEqual(r["gap"], 0)
        wet = set(self.closet.scoring["rain_avoid_materials"])
        by_id = {it["id"]: it for it in self.closet.items}
        for r in ps.daily(self.presets, self.closet, "commute", 5, rain=True):
            self.assertFalse(any(by_id[i]["material"] in wet for i in r["items"].values()))

    def test_every_garment_that_fits_now_is_in_some_outfit(self):
        """12-21에 입은 노스페이스 패딩을 비롯해 편한 옷 여섯 벌이 어떤 날씨에도 안 나왔습니다. 편한 캐주얼인데 격식 1(추리닝)로 적혀 있었습니다."""
        shown = {i for by_band in self.presets["items"].values() for recs in by_band.values()
                 for r in recs for i in r["items"].values()}
        self.assertEqual([f'{it["id"]} {it["name"]}' for it in self.closet.items
                          if it["id"] not in shown and it.get("fits_now") != "too_small"], [])

    def test_thumbnails_exist_for_every_real_item(self):
        for it in self.closet.items:
            self.assertTrue((ROOT / "web" / "assets" / "thumbs" / f'{it["id"]}.webp').is_file(), it["id"])


class PickPresetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.presets = ps.load()

    def pick(self, date=MON, **kw):
        return choose.pick_presets(self.closet, self.presets, choose.plan(date, WX), **kw)

    def test_two_outfits_from_the_presets_one_layered_at_most(self):
        rows = self.pick()
        self.assertEqual(len(rows), 2)
        self.assertLessEqual(sum(choose.is_layered(r["outfit"]) for r in rows), 1)
        for r in rows:
            self.assertIn(choose._key(r["outfit"]),
                          [ps.key(x) for x in ps.daily(self.presets, self.closet, r["tpo"], r["temp"], r["rain"])])
        clothes = [i for r in rows for i in choose._key(r["outfit"])]
        self.assertEqual(len(clothes), len(set(clothes)))                 # 같은 날 같은 옷 없음

    def test_yesterdays_clothes_and_outfits_are_avoided(self):
        first = self.pick()
        worn = set().union(*(choose._key(r["outfit"]) for r in first))
        again = self.pick(avoid=Counter({i: 7 for i in worn}), recent={choose._key(r["outfit"]) for r in first},
                          skip={1: worn})
        self.assertFalse(worn & set().union(*(choose._key(r["outfit"]) for r in again)))

    def test_a_week_of_cards_keeps_changing(self):
        history, seen = [], []
        for n in range(7):
            date = MON + dt.timedelta(days=n)
            rows = choose.pick_presets(self.closet, self.presets, choose.plan(date, WX), records.recent_avoid(history, date),
                                   records.recent_keys(history, date), records.recent_items(history, date))
            self.assertEqual(len(rows), 2)
            seen += [choose._key(r["outfit"]) for r in rows]
            history.append({"date": date.isoformat(), "outfits": [
                {"tpo": r["tpo"], "items": {s: it["id"] for s, it in r["outfit"].items.items()}} for r in rows]})
        self.assertEqual(len(set(seen)), len(seen))                       # 일주일 동안 같은 코디 없음


class ByItemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.presets = ps.load()

    def test_each_item_gets_outfits_that_contain_it(self):
        got = choose.by_item(self.closet, self.presets, MON, WX)
        self.assertGreater(len(got), 30)
        for item_id, rows in got.items():
            self.assertLessEqual(len(rows), ps.ITEM_EACH)
            for r in rows:
                self.assertEqual(r["tpo"], ps.ANY)                        # 상황(출퇴근·데이트)을 나누지 않음
                self.assertIn(item_id, [it["id"] for it in r["outfit"].items.values()])

    def test_colder_band_comes_after_todays(self):
        """기온에 맞춰 입힐 때는 한 단계 추운 구간의 조합도 봅니다. 오늘 구간에 없는 옷은 그래도 없습니다."""
        band, items = band_of(self.closet, 6), self.presets["items"]
        here = next(i for i, by_band in items.items() if {str(band), str(band + 1)} <= set(by_band))
        self.assertEqual(ps.for_item(self.presets, self.closet, here, 6), items[here][str(band)])
        self.assertEqual(ps.for_item(self.presets, self.closet, here, 6, colder=1), items[here][str(band)] + items[here][str(band + 1)])
        only_colder = {"items": {"x": {str(band + 1): [{"items": {}}]}}}
        self.assertEqual(ps.for_item(only_colder, self.closet, "x", 6, colder=1), [])
        coldest = items[here][str(len(bands(self.closet)) - 1)]
        self.assertEqual(ps.for_item(self.presets, self.closet, here, -20, colder=1), coldest)

    def test_stored_shirt_under_a_knit_counts_as_layered(self):
        rec = next(r for by_band in self.presets["items"].values() for rs in by_band.values() for r in rs if "inner" in r["items"])
        self.assertTrue(ps.to_outfit(self.closet, rec).needs_inner)

    def test_the_down_jacket_is_there_from_a_chilly_day_to_the_cold_snap(self):
        """노스페이스 패딩. 영하로 내려가는 날은 딱 좋고, 아침 영하 13℃(12-26 예보)에도 거의 맞는 조합이 있어야 합니다."""
        days = {"12-24": (5.8, -.8, 7.9, .1, -.8), "12-25": (3.3, -12.6, 2.3, -14, -.8), "12-28": (1.9, -11.4, 2.8, -10.6, -5.6),
                "12-26": (-5.1, -12.1, -8.3, -12.4, -12.6)}
        for day, (high, low, day_feel, night_feel, morning) in days.items():
            forecast = dict(high=high, low=low, day_feel=day_feel, night_feel=night_feel, day_rain=0, night_rain=0)
            got = choose.by_item(self.closet, self.presets, dt.date.fromisoformat(f"2026-{day}"), forecast, outside=weather.outside(forecast, morning))
            self.assertIn("outer-032", got, day)
            self.assertLessEqual(got["outer-032"][0]["outfit"].weather_gap, 1 if day == "12-26" else 0, day)

    def test_hot_day_has_no_coats(self):
        hot = choose.by_item(self.closet, self.presets, MON, dict(WX, day_feel=31, night_feel=27))
        by_id = {it["id"]: it for it in self.closet.items}
        self.assertFalse(any(by_id[i]["slot"] == "outer" for i in hot))


class MainTest(unittest.TestCase):
    def run_main(self, extra=()):
        with tempfile.TemporaryDirectory() as tmp:
            code = dc.main(ARGS + list(extra) + ["--out", tmp])
            page = (Path(tmp) / "page" / "index.html").read_text(encoding="utf-8")
            payload = (Path(tmp) / "1207_월_코디.json").read_text(encoding="utf-8")
            self.history = (Path(tmp) / "history.json").exists()
        return code, page, payload

    def test_page_takes_outfits_from_presets_and_has_the_item_picker(self):
        import json
        code, page, payload = self.run_main()
        payload = json.loads(payload)
        self.assertEqual(code, 0)
        self.assertFalse(self.history)                                    # 추천을 안 보여 주는 날은 기록도 안 남김
        self.assertEqual(payload["source"], "preset")
        self.assertEqual(payload["outfits"], [])                          # 안 보여 주는 상황별 2안은 만들지도 않음
        self.assertIn("이 옷으로 입기", page)
        self.assertIn("<details><summary>자켓", page)                     # 종류별로 접었다 펴기
        self.assertIn("이 조합으로 결정", page)
        self.assertIn("open(i,true)", page)                               # 조합 속 다른 옷을 누르면 그 옷의 조합으로
        self.assertIn('class="mine"', page)                               # 정한 코디가 뜨는 자리
        self.assertFalse(payload["recommend"])                            # 위쪽 추천 2안은 뺌(사용자 결정 12-14)
        self.assertNotIn('<span class="n">', page)
        for it in payload["catalog"].values():
            self.assertTrue(it["group"])
        self.assertIn('id="picker-data"', page)
        self.assertTrue(payload["by_item"])
        for rows in payload["by_item"].values():
            for o in rows:
                self.assertLessEqual(set(o["items"].values()), set(payload["catalog"]))

    def test_live_and_stale_presets_fall_back_to_combining_on_the_spot(self):
        import contextlib
        import io
        import json
        code, page, payload = self.run_main(["--live"])
        self.assertEqual((code, json.loads(payload)["source"]), (0, "live"))
        self.assertNotIn("이 옷으로 입기", page)
        self.assertIn('<span class="n">', page)                           # 옷 고르기가 없으면 추천은 보여 줌
        self.assertTrue(self.history)
        with tempfile.TemporaryDirectory() as tmp:
            stale = Path(tmp) / "presets.json"
            ps.save(dict(ps.load(), source="old"), stale)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code, page, payload = self.run_main(["--presets", str(stale)])
        self.assertEqual((code, json.loads(payload)["source"]), (0, "live"))
        self.assertIn("프리셋이 낡았습니다", err.getvalue())


class GroupTest(unittest.TestCase):
    def test_every_real_item_kind_has_a_group(self):
        from closet.labels import OTHER_GROUP, group
        closet = data.real_only(data.load())
        for it in closet.items:
            if it["slot"] in ("outer", "top", "bottom"):
                self.assertNotEqual(group(it), OTHER_GROUP, it["category"])


if __name__ == "__main__":
    unittest.main()
