"""매일 아침 코디 카드(scripts/daily_card.py)."""
import contextlib
import datetime as dt
import io
import importlib.util
import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from closet import choose, data, labels, records, today, weather
from closet import presets as ps

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("daily_card", ROOT / "scripts" / "daily_card.py")
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)

MON, SAT = dt.date(2026, 12, 7), dt.date(2026, 12, 5)
FIVE = (("commute", 3), ("social", 1), ("date", 1))
WX = {"day_feel": 11, "night_feel": 4, "day_rain": 49, "night_rain": 50}


class PlanTest(unittest.TestCase):
    def test_weekday_split_and_temps(self):
        rows = choose.plan(MON, WX, split=FIVE)
        self.assertEqual(rows[0][2:], (7.5, True))       # 출퇴근: 낮·밤 평균, 낮 49%·밤 50% → 하나라도 50%면 비
        self.assertEqual(rows[1][2:], (4, True))         # 평일 저녁 모임: 밤 체감, 밤 50%는 비

    def test_two_outfits_a_day(self):
        mon, tue = choose.plan(MON, WX), choose.plan(MON + dt.timedelta(days=1), WX)
        self.assertEqual([n for _, n, *_ in mon], [1, 1])
        self.assertEqual(mon[0][0], "commute")
        self.assertEqual({mon[1][0], tue[1][0]}, {"social", "date"})      # 저녁 약속은 하루씩 번갈아
        sat = choose.plan(SAT, WX)
        self.assertEqual([(t, n) for t, n, *_ in sat], [("social", 1), ("date", 1)])
        self.assertEqual(sat[0][2:], (7.5, True))

    def test_weekday_commute_rains_when_only_the_night_does(self):
        wx = {"day_feel": 11, "night_feel": 4, "day_rain": 30, "night_rain": 80}
        self.assertEqual(choose.plan(MON, wx, split=FIVE)[0][2:], (7.5, True))
        self.assertEqual(choose.plan(MON, dict(wx, night_rain=20), split=FIVE)[0][2:], (7.5, False))

    def test_daily_constants_come_from_scoring_yaml(self):
        daily = data.load().scoring["daily"]
        self.assertEqual((records.HISTORY_DAYS, records.SKIP_DAYS, records.KEEP_DAYS),
                         (daily["history_days"], daily["skip_days"], daily["keep_days"]))
        self.assertEqual(choose.TODAY_WEIGHT, records.HISTORY_DAYS + 2)
        closet = data.load()
        closet.scoring["daily"]["layered_share"] = 0.2
        self.assertEqual(choose.max_layered(closet, 5), 1)
        self.assertEqual(choose.max_layered(closet, 10), 2)

    def test_split_override(self):
        self.assertEqual(dc.parse_split("commute=2,date=3"), (("commute", 2), ("date", 3)))


class PickTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())

    def test_five_real_outfits_without_duplicates(self):
        rows = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE))
        self.assertEqual(len(rows), 5)
        self.assertEqual(len({choose._key(r["outfit"]) for r in rows}), 5)
        for r in rows:
            lo, hi = self.closet.tpo[r["tpo"]]["formality"]
            self.assertNotIn("shoes", r["outfit"].items)         # 실제 신발이 없으면 신발 없는 코디
            for slot, it in r["outfit"].items.items():
                self.assertTrue(it.get("photo"), it["id"])
                self.assertTrue(lo <= it["formality"] <= hi)

    def test_history_pushes_back_recent_clothes(self):
        first = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE))
        history = [{"date": "2026-12-06", "outfits": [
            {"tpo": r["tpo"], "items": {s: it["id"] for s, it in r["outfit"].items.items()}} for r in first]}]
        avoid = records.recent_avoid(history, MON)
        self.assertTrue(avoid)
        self.assertTrue(all(v == records.HISTORY_DAYS for v in avoid.values()))   # 어제 옷을 가장 세게 미룸
        self.assertTrue(all(v == 1 for v in records.recent_avoid(history, MON + dt.timedelta(days=6)).values()))
        self.assertFalse(records.recent_avoid(history, MON + dt.timedelta(days=7)))
        again = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE), avoid)
        self.assertNotEqual([choose._key(r["outfit"]) for r in again], [choose._key(r["outfit"]) for r in first])

    def test_short_tpo_spills_over(self):
        real = choose._pick_tpo
        choose._pick_tpo = lambda closet, ctx, n, state: [] if ctx.tpo == "social" else real(closet, ctx, n, state)
        try:
            rows = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE))
        finally:
            choose._pick_tpo = real
        self.assertEqual(len(rows), 5)                     # 모임 1칸이 출퇴근으로 넘어감
        self.assertEqual(Counter(r["tpo"] for r in rows), Counter(commute=4, date=1))

    def test_save_history_replaces_same_day(self):
        rows = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "h.json"
            records.save_history(path, [], MON, rows)
            records.save_history(path, records.load_history(path), MON, rows)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([d["date"] for d in saved], ["2026-12-07"])
            self.assertEqual(records.load_history(Path(tmp) / "없음.json"), [])

    def test_html_hides_sample_shoes(self):
        rows = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE))
        html = dc.render_html(today.to_json(self.closet, MON, WX, rows))
        self.assertIn("신발은 아직 옷장에 없음", html)
        self.assertNotIn("사진 없음", html)
        self.assertEqual(html.count('class="n"'), 5)

    def test_card_and_page_use_shared_words(self):
        rows = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE))
        payload = today.to_json(self.closet, MON, WX, rows)
        brands = {it["brand"] for o in payload["outfits"] for it in o["items"].values()}
        for html in (dc.render_html(payload), today.render_page(payload, WX)):
            for old in ("넣어 입기", "빼서 입기"):
                self.assertNotIn(old, html)
            self.assertNotIn("text-transform", html)
            self.assertNotIn("액세서리</", html)                 # 액세서리 칸은 옷 종류(머플러 등)
            for brand in brands:
                self.assertIn(f">{brand.replace(chr(39), '&#x27;')}<", html)   # brands.yaml name 그대로(대문자 변환 없음)
            self.assertIn("℃", html)
        self.assertEqual(payload["outfits"][0]["tpo_label"], self.closet.tpo[rows[0]["tpo"]]["label"])
        self.assertTrue(all(it["kind"] for o in payload["outfits"] for it in o["items"].values()))

    def test_same_day_outfits_do_not_share_outer_and_top(self):
        for wx in (WX, {"day_feel": 5, "night_feel": -1, "day_rain": 0, "night_rain": 0}):
            rows = choose.pick(self.closet, choose.plan(MON, wx, split=FIVE))
            pairs = [choose._pair(r["outfit"]) for r in rows]
            self.assertEqual(len(pairs), len(set(pairs)))

    def test_recent_outfits_are_not_repeated(self):
        first = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE))
        history = [{"date": "2026-12-06", "outfits": [
            {"tpo": r["tpo"], "items": {s: it["id"] for s, it in r["outfit"].items.items()}} for r in first]}]
        again = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE), records.recent_avoid(history, MON), records.recent_keys(history, MON))
        self.assertFalse({choose._key(r["outfit"]) for r in again} & {choose._key(r["outfit"]) for r in first})

    def test_layered_outfits_are_capped_by_layered_share(self):
        for wx in (WX, {"day_feel": 8, "night_feel": 2.5, "day_rain": 0, "night_rain": 0},
                   {"day_feel": 1, "night_feel": -6, "day_rain": 0, "night_rain": 0}):
            rows = choose.pick(self.closet, choose.plan(MON, wx, split=FIVE))
            self.assertEqual(len(rows), 5)
            self.assertLessEqual(sum(choose.is_layered(r["outfit"]) for r in rows), choose.max_layered(self.closet, 5))

    def test_yesterdays_clothes_are_skipped(self):
        history, wx = [], {"day_feel": 8, "night_feel": 3, "day_rain": 0, "night_rain": 0}
        seen = {}
        for i in range(4):
            day = MON + dt.timedelta(days=i)
            rows = choose.pick(self.closet, choose.plan(day, wx, split=FIVE), records.recent_avoid(history, day),
                           records.recent_keys(history, day), records.recent_items(history, day))
            ids = {it["id"] for r in rows for s, it in r["outfit"].items.items() if s in ps.CLOTHES}
            self.assertFalse(ids & seen.get(i - 1, set()), i)           # 어제 옷은 안 나옴
            self.assertFalse(any(r["outfit"].weather_gap for r in rows), i)
            seen[i] = ids
            history.append({"date": day.isoformat(), "outfits": [
                {"tpo": r["tpo"], "items": {s: it["id"] for s, it in r["outfit"].items.items()}} for r in rows]})

    def test_skipped_clothes_come_back_when_closet_runs_short(self):
        tops = {it["id"] for it in self.closet.items if it["slot"] == "top"}
        rows = choose.pick(self.closet, choose.plan(MON, WX, split=FIVE), skip={1: tops})
        self.assertEqual(len(rows), 5)
        self.assertTrue(choose.pick.reused)

    def test_default_card_has_two_outfits_and_one_layered_at_most(self):
        rows = choose.pick(self.closet, choose.plan(MON, WX))
        self.assertEqual(len(rows), 2)
        self.assertLessEqual(sum(choose.is_layered(r["outfit"]) for r in rows), 1)
        html = dc.render_html(today.to_json(self.closet, MON, WX, rows, planned=2))
        self.assertIn("오늘의 2안", html)
        self.assertNotIn("안만 가능", html)


    def test_notify_text_is_weather_only_and_page_shows_outfits(self):
        rows = choose.pick(self.closet, choose.plan(MON, WX))
        payload = today.to_json(self.closet, MON, WX, rows)
        wx = dict(WX, high=12.3, low=6.2)
        self.assertEqual(today.notify_text(MON, wx), "12/7 월요일 · 최고 12℃ 최저 6℃ 비 50% 우산 · 오늘 착장 확인")
        self.assertIn("최고 11℃ 최저 4℃", today.notify_text(MON, WX))      # 최고·최저가 없으면 체감기온
        page = today.render_page(payload, wx)
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        self.assertIn("<b>12℃</b><span>최고</span>", page)
        self.assertEqual(page.count("<section>"), 2)
        self.assertIn("data:image/webp;base64,", page)
        self.assertNotIn("file://", page)


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.rows = choose.pick(cls.closet, choose.plan(MON, WX))
        cls.payload = today.to_json(cls.closet, MON, WX, cls.rows)

    def test_headline_then_feel_with_degree_sign(self):
        wx = dict(WX, high=7, low=3, day_rain=91)
        line = today.to_json(self.closet, MON, wx, self.rows)["weather"]
        self.assertTrue(line.startswith("최고 7℃ 최저 3℃ 비 91% 우산 · "), line)
        self.assertIn("체감 낮 11℃ · 밤 4℃", line)
        self.assertNotIn("°C", line)
        card = dc.render_html(self.payload)
        self.assertNotIn("°", card.replace("℃", ""))
        page = today.render_page(self.payload, wx)
        self.assertNotIn("°", page.replace("℃", ""))

    def test_page_title_date_attribute_and_keep_all(self):
        page = today.render_page(self.payload, WX)
        self.assertIn("<title>오늘의 착장 · 12/7 월요일</title>", page)
        self.assertIn('<main data-date="2026-12-07">', page)
        self.assertNotIn("data-failed", page)
        self.assertIn("word-break:keep-all", page)
        self.assertIn("word-break:keep-all", dc.render_html(self.payload))

    def test_failure_page_and_notice(self):
        page = today.render_failure_page(dt.date(2026, 12, 10), "날씨를 받지 못했습니다 <b>")
        self.assertIn("오늘 코디를 만들지 못했습니다", page)
        self.assertIn("날씨를 받지 못했습니다 &lt;b&gt;", page)
        self.assertIn('data-date="2026-12-10"', page)
        self.assertIn('data-failed="1"', page)
        self.assertIn("<title>오늘의 착장 · 12/10 목요일</title>", page)
        self.assertEqual(today.failure_notice(dt.date(2026, 12, 10), "날씨를 받지 못했습니다"),
                         "12/10 목요일 · 코디를 만들지 못했습니다 · 날씨를 받지 못했습니다")


ARGS = ["--date", "2026-12-07", "--day-feel", "11", "--night-feel", "4", "--day-rain", "30", "--night-rain", "80"]


class MainTest(unittest.TestCase):
    def run_main(self, argv, to_png=None):
        real = dc.to_png
        if to_png is not None:
            dc.to_png = to_png
        try:
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                code = dc.main(argv + ["--out", tmp])
                files = {str(p.relative_to(tmp)): p.read_text(encoding="utf-8")
                         for p in Path(tmp).rglob("*") if p.is_file() and p.suffix != ".png"}
                return code, files, err.getvalue()
        finally:
            dc.to_png = real

    def test_date_is_always_required(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            dc.main(ARGS[2:] + ["--out", "/tmp/never-written"])
        self.assertEqual(cm.exception.code, 2)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            dc.main(["--failed", "사유", "--out", "/tmp/never-written"])
        self.assertEqual(cm.exception.code, 2)

    def test_weather_arguments_are_required_unless_failed(self):
        for argv in (["--date", "2026-12-07"], ARGS[:-2]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                dc.main(argv + ["--out", "/tmp/never-written"])
            self.assertEqual(cm.exception.code, 2)

    def test_png_failure_keeps_the_other_four_and_exits_3(self):
        def boom(html_text, path):
            raise RuntimeError("no chromium")
        code, files, err = self.run_main(ARGS + ["--live"], to_png=boom)      # 프리셋 없이: 추천을 보여 주고 기록도 남김
        self.assertEqual(code, 3)
        self.assertIn("PNG", err)
        self.assertEqual(sorted(files), ["1207_월_코디.json", "1207_월_코디_알림.txt",
                                         "history.json", "page/index.html"])
        self.assertIn('data-date="2026-12-07"', files["page/index.html"])
        self.assertEqual(json.loads(files["1207_월_코디.json"])["date"], "2026-12-07")
        self.assertEqual(json.loads(files["history.json"])[0]["date"], "2026-12-07")

    def test_normal_run_exits_0(self):
        calls = []
        code, files, _ = self.run_main(ARGS + ["--live"], to_png=lambda h, p: calls.append(p))
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(files), 4)

    def test_failed_writes_only_page_and_notice_and_leaves_history_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp) / "history.json"
            hist.write_text('[{"date": "2026-12-06", "outfits": []}]', encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                code = dc.main(["--date", "2026-12-10", "--failed", "날씨를 받지 못했습니다", "--out", tmp])
            self.assertEqual(code, 0)
            names = sorted(str(p.relative_to(tmp)) for p in Path(tmp).rglob("*") if p.is_file())
            self.assertEqual(names, ["1210_목_코디_알림.txt", "history.json", "page/index.html"])
            self.assertEqual(hist.read_text(encoding="utf-8"), '[{"date": "2026-12-06", "outfits": []}]')
            page = (Path(tmp) / "page" / "index.html").read_text(encoding="utf-8")
            self.assertIn('data-failed="1"', page)
            self.assertEqual((Path(tmp) / "1210_목_코디_알림.txt").read_text(encoding="utf-8").strip(),
                             "12/10 목요일 · 코디를 만들지 못했습니다 · 날씨를 받지 못했습니다")

    def test_failed_does_not_create_history_when_absent(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            dc.main(["--date", "2026-12-10", "--failed", "사유", "--out", tmp])
            self.assertFalse((Path(tmp) / "history.json").exists())


class RobustTest(unittest.TestCase):
    def test_broken_history_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "h.json"
            for text in ("{}", "[1]", '[{"date": null}]', '[{"date": "2026-12-06", "outfits": null}]', "깨짐"):
                path.write_text(text, encoding="utf-8")
                history = records.load_history(path)
                self.assertFalse(records.recent_avoid(history, MON))

    def test_degrees(self):
        self.assertEqual([labels.deg(x) for x in (-0.4, 7.5, 2.5, -2.5, 11.1)], [0, 8, 3, -3, 11])


if __name__ == "__main__":
    unittest.main()


class SpotlightTest(unittest.TestCase):
    """오늘의 한 벌: 페이지 맨 위에 날씨에 맞춘 옷 하나만 제안."""

    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.presets = ps.load(ps.PATH)

    def pick(self, date, day, night, log=()):
        wx = {"day_feel": day, "night_feel": night, "day_rain": 10, "night_rain": 10}
        picker = choose.by_item(self.closet, self.presets, date, wx)
        temp, rain = weather.conditions(weather.load_rules(), "commute", date, wx, 50)
        return choose.spotlight(self.closet, picker, temp, rain, log, date), picker, wx

    def test_cold_day_suggests_one_outer_and_warm_day_a_top(self):
        if self.presets is None:
            self.skipTest("프리셋 없음")
        cold, picker, _ = self.pick(MON, 3, 0)
        self.assertEqual(cold["slot"], "outer")
        self.assertIn(cold["id"], picker)
        self.assertGreaterEqual(cold["combos"], 1)
        self.assertIn("체감 2℃", cold["reason"])
        warm, _, _ = self.pick(MON, 22, 18)
        self.assertEqual(warm["slot"], "top")

    def test_cold_snap_is_not_called_a_day_around_zero(self):
        if self.presets is None:
            self.skipTest("프리셋 없음")
        snap, _, _ = self.pick(MON, -8, -17)
        self.assertIn("한파", snap["reason"])
        self.assertNotIn("0℃ 언저리", snap["reason"])
        self.assertIn("0℃ 언저리", self.pick(MON, 1, -5)[0]["reason"])

    def test_hard_to_wear_garment_is_not_suggested(self):
        """부클 자켓(easy_only)은 사용자가 입기 어렵다고 한 옷입니다(12-11). 12-23에 '오늘의 한 벌'로 나왔습니다."""
        if self.presets is None:
            self.skipTest("프리셋 없음")
        log, picked = [], set()
        for n in range(12):
            date = MON + dt.timedelta(days=n)
            spot, picker, _ = self.pick(date, 9, 3, log)
            picked.add(spot["id"])
            log.append({"date": date.isoformat(), "id": spot["id"]})
        self.assertIn("outer-028", picker)
        self.assertNotIn("outer-028", picked)

    def test_recent_spotlights_are_not_repeated(self):
        if self.presets is None:
            self.skipTest("프리셋 없음")
        first, _, _ = self.pick(MON, 3, 0)
        log = [{"date": (MON - dt.timedelta(days=1)).isoformat(), "id": first["id"]}]
        second, _, _ = self.pick(MON, 3, 0, log)
        self.assertNotEqual(first["id"], second["id"])

    def test_page_shows_spotlight_above_the_picker_and_log_roundtrips(self):
        if self.presets is None:
            self.skipTest("프리셋 없음")
        spot, picker, wx = self.pick(MON, 3, 0)
        payload = today.to_json(self.closet, MON, wx, [], picker=picker, source="preset", spot=spot)
        page = today.render_page(payload, wx)
        self.assertEqual(page.count('<section class="spot">'), 1)
        self.assertIn(f'data-open="{spot["id"]}"', page)
        self.assertIn("이 옷은 어떠세요?", page)
        self.assertLess(page.index('class="spot"'), page.index('class="pick"'))
        self.assertIn("낮·밤 평균 체감", spot["reason"])        # 위의 낮·밤 체감과 다른 숫자라 출처를 밝힘
        self.assertIn(".spot.done{display:none}", page)           # 코디를 정하면 한 벌 제안은 접힘
        self.assertIn("document.body.style.overflow='';trail=[]", page)   # 창을 닫으면 뒤로 가기 길도 비움
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spotlight.json"
            records.save_spotlight(path, [], MON, spot["id"])
            self.assertEqual(records.load_spotlight(path), [{"date": MON.isoformat(), "id": spot["id"]}])
        self.assertEqual(records.load_spotlight(Path("/없는/파일")), [])
        self.assertIsNone(choose.spotlight(self.closet, {}, 3, False))


class SnowTest(unittest.TestCase):
    """AccuWeather의 비 확률에는 눈이 들어 있지 않습니다(12-27 예보: 비 0%, 눈 60%)."""

    SNOW = {"day_feel": 1, "night_feel": -5, "day_rain": 0, "night_rain": 0, "day_snow": 60, "night_snow": 60}

    def test_snow_counts_as_rain_and_is_called_snow(self):
        rules = weather.load_rules()
        self.assertEqual(weather.conditions(rules, "commute", MON, self.SNOW), (-2, True))
        self.assertIn("눈 60% 우산", today.headline(self.SNOW))
        self.assertIn("비 57% 우산", today.headline(dict(self.SNOW, day_rain=57, day_snow=29, night_snow=25)))
        self.assertIn("비·눈 60% 우산", today.headline(dict(self.SNOW, day_rain=50)))
        self.assertIn("비 0%", today.headline({k: v for k, v in self.SNOW.items() if "snow" not in k}))

    def test_command_takes_snow(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dc.main(["--date", "2026-12-27", "--day-feel", "1", "--night-feel", "-5", "--day-rain", "0",
                                      "--night-rain", "0", "--day-snow", "60", "--night-snow", "60", "--out", tmp, "--no-png"]), 0)
            self.assertIn("눈 60% 우산", (Path(tmp) / "1227_일_코디_알림.txt").read_text(encoding="utf-8"))
            self.assertIn("<span>눈</span>", (Path(tmp) / "page" / "index.html").read_text(encoding="utf-8"))


class MorningTest(unittest.TestCase):
    """아침에 예보를 다시 읽어 알림은 늘 새 예보로, 착장은 크게 바뀐 날만 다시(사용자 12-24: "아침에 다시 확인")."""

    NIGHT = {"day_feel": 2, "night_feel": -5, "day_rain": 0, "night_rain": 0, "day_snow": 10, "night_snow": 0, "high": 3, "low": -4}

    def test_what_counts_as_a_big_change(self):
        def change(**kw):
            return weather.big_change(self.NIGHT, {**self.NIGHT, **kw})
        self.assertEqual(change(), "")
        self.assertEqual(change(high=5.9, low=-6.9, day_snow=49), "")
        self.assertIn("비·눈", change(day_snow=50))
        self.assertIn("비·눈", change(night_rain=70))
        self.assertIn("최고", change(high=0))
        self.assertIn("밤 체감", change(night_feel=-8))
        rainy = {**self.NIGHT, "day_rain": 60}
        self.assertEqual(weather.big_change(rainy, {**rainy, "day_rain": 90}), "")
        self.assertIn("비·눈", weather.big_change(rainy, {**rainy, "day_rain": 0, "day_snow": 60}))
        self.assertTrue(weather.big_change({}, self.NIGHT))

    def run_day(self, tmp, *extra, **kw):
        argv = [x for k, v in {**self.NIGHT, **kw}.items() for x in (f"--{k.replace('_', '-')}", str(v))]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dc.main(["--date", "2026-12-28", "--out", tmp, "--no-png", *argv, *extra]), 0)
        return out.getvalue()

    def test_morning_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            page, saved = Path(tmp) / "page" / "index.html", Path(tmp) / "1228_월_코디.json"
            notice = Path(tmp) / "1228_월_코디_알림.txt"
            self.run_day(tmp)
            before = (page.read_bytes(), saved.read_bytes())
            self.assertIn("착장: 그대로", self.run_day(tmp, "--if-changed", high=4, day_snow=40))
            self.assertEqual((page.read_bytes(), saved.read_bytes()), before)
            self.assertIn("최고 4℃ 최저 -4℃ 눈 40%", notice.read_text(encoding="utf-8"))
            self.assertIn("착장: 다시 만듦", self.run_day(tmp, "--if-changed", day_snow=60))
            self.assertNotEqual(page.read_bytes(), before[0])
            self.assertIn("눈 60% 우산", notice.read_text(encoding="utf-8"))
            self.assertIn("착장: 그대로", self.run_day(tmp, "--if-changed", day_snow=60))

    def test_builds_when_last_night_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                dc.main(["--date", "2026-12-28", "--failed", "사유", "--out", tmp])
            self.assertIn("착장: 다시 만듦", self.run_day(tmp, "--if-changed"))
            self.assertNotIn("만들지 못했습니다", (Path(tmp) / "page" / "index.html").read_text(encoding="utf-8"))


PAGE_JS = """
const {chromium} = require('playwright');
(async () => {
  const browser = await chromium.launch(), out = {};
  const open = async (wait) => {
    const page = await (await browser.newContext({viewport: {width: 390, height: 844}})).newPage();
    await page.addInitScript((wait) => {
      window.saved = []; window.broken = false;
      const doc = (path) => ({get: async () => ({exists: false, metadata: {fromCache: false}}), delete: async () => {},
        set: async (d) => { if (window.broken) throw {code: 'unavailable'}; window.saved.push([path, d.items]); }});
      window.claude = {use: () => new Promise((ok) => setTimeout(() => ok({doc}), wait))};
    }, wait);
    await page.goto('file://' + process.argv[1], {waitUntil: 'domcontentloaded'});
    return page;
  };
  const decide = async (page) => { await page.click('.spot button'); await page.click('.choose'); };
  let page = await open(1200);
  await decide(page);
  await page.waitForFunction(() => window.saved.length === 1);
  out.late = await page.evaluate(() => window.saved[0]);
  page = await open(0);
  await page.evaluate(() => { window.broken = true; });
  await decide(page);
  await page.waitForSelector('.unsaved:not([hidden])');
  await page.evaluate(() => { window.broken = false; });
  await page.click('.unsaved button');
  await page.waitForFunction(() => window.saved.length === 1);
  out.warned_after_retry = await page.isVisible('.unsaved');
  out.found = {};
  for (const q of ['유니클로 화이트', '엔가', '없는옷']) {
    await page.fill('.find input', q);
    out.found[q] = await page.evaluate(() => [...document.querySelectorAll('.items button')].filter((b) => b.offsetParent).map((b) => b.dataset.id));
  }
  out.none = await page.isVisible('.none');
  await page.fill('.find input', '');
  await page.evaluate(() => document.querySelector('.items button').click());
  out.swaps = [];
  const look = () => page.evaluate(() => [...document.querySelector('.sheet').querySelectorAll('.combo')].map((c) =>
    Object.fromEntries([...c.querySelectorAll('figure')].map((f) => [f.querySelector('.slot').textContent, f.querySelector('.name').textContent]))));
  const n = await page.evaluate(() => document.querySelectorAll('.combo').length);
  for (let i = 0; i < n; i++) {
    const button = await page.$(`.combo:nth-of-type(${i + 1}) [data-swap=bottom]`);
    if (!button) continue;
    const before = (await look())[i]; await button.click(); out.swaps.push([before, (await look())[i]]);
  }
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
"""


class PageScriptTest(unittest.TestCase):
    """페이지를 휴대폰 크기 브라우저로 열어 누릅니다."""

    def test_save_find_and_swap(self):
        import shutil
        import subprocess
        if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
            self.skipTest("브라우저 없음")
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                dc.main(["--date", "2026-12-24", "--day-feel", "8", "--night-feel", "0", "--day-rain", "0", "--night-rain", "0",
                         "--high", "6", "--low", "-1", "--morning", "0", "--out", tmp, "--no-png"])
            run = subprocess.run(["node", "-e", PAGE_JS, str(Path(tmp) / "page" / "index.html")],
                                 capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        got = json.loads(run.stdout)
        self.assertEqual(got["late"][0], "picks/2026-12-24")         # db가 늦게 열려도 먼저 누른 결정이 저장됨
        self.assertIn("bottom", got["late"][1])
        self.assertFalse(got["warned_after_retry"])
        self.assertIn("top-033", got["found"]["유니클로 화이트"])      # 사용자가 부르는 이름(브랜드는 jw anderson)
        self.assertTrue(got["found"]["엔가"])
        self.assertEqual(got["found"]["없는옷"], [])
        self.assertTrue(got["none"])
        self.assertTrue(got["swaps"])
        for before, after in got["swaps"]:
            self.assertNotEqual(before.pop("하의"), after.pop("하의"))
            before.pop("머플러", None), after.pop("머플러", None)
            self.assertEqual(before, after)                            # 하의 말고는 그대로


class SearchWordsTest(unittest.TestCase):
    def test_names_the_user_says_find_the_garment(self):
        closet = data.load()
        words = data._read(data.DATA_DIR, "search.yaml")
        by_id = {it["id"]: it for it in closet.items}
        self.assertLessEqual(set(words["items"]), set(by_id))
        self.assertLessEqual(set(words["brands"]), set(closet.brands))
        self.assertLessEqual(set(words["colors"]), set(closet.colors))
        found = today.search_words(closet, by_id["outer-025"], words)
        for said in ("주황색워크자켓", "엔가", "베드포드", "갈색"):
            self.assertIn(said, found)

    def test_every_real_garment_has_a_color_button(self):
        for it in data.real_only(data.load()).items:
            self.assertTrue(labels.color_chip(it), it["id"])


class WornTest(unittest.TestCase):
    """입은 옷 이어 받기: '이 조합으로 결정'한 코디를 다음 날 제안에서 미룹니다."""

    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.presets = ps.load(ps.PATH)

    def setUp(self):
        if self.presets is None:
            self.skipTest("프리셋 없음")

    ARGS = ["--day-feel", "3", "--night-feel", "0", "--day-rain", "10", "--night-rain", "10", "--no-png"]

    def run_day(self, tmp, date, *extra):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(dc.main(["--date", date, "--out", tmp, *self.ARGS, *extra]), 0)
        day = dt.date.fromisoformat(date)
        stem = f"{day:%m%d}_{labels.WEEKDAYS[day.weekday()]}_코디"
        return json.loads((Path(tmp) / f"{stem}.json").read_text(encoding="utf-8"))

    def test_worn_outfit_is_logged_and_kept_out_of_the_next_spotlight(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.run_day(tmp, "2026-12-07")
            spot = first["spotlight"]["id"]
            combo = first["by_item"][spot][0]["items"]
            (Path(tmp) / records.SPOTLIGHT_FILE).unlink()          # 제안 기록 없이도 입은 옷만으로 미뤄지는지
            second = self.run_day(tmp, "2026-12-08", "--worn", ",".join(list(combo.values()) + ["없는-옷"]))
            log = records.load_worn(Path(tmp) / records.WORN_FILE)
            self.assertEqual(log, [{"date": "2026-12-07", "items": sorted(combo.values())}])
            self.assertEqual(second["worn"], sorted(combo.values()))
            self.assertNotIn(second["spotlight"]["id"], combo.values())
            self.assertIn("어제 입음", (Path(tmp) / "page" / "index.html").read_text(encoding="utf-8"))
            third = self.run_day(tmp, "2026-12-09")           # 그제 입은 옷은 '어제 입음'이 아님
            self.assertEqual(third["worn"], [])

    def test_combos_with_yesterdays_other_clothes_go_last(self):
        wx = {"day_feel": 3, "night_feel": 0, "day_rain": 10, "night_rain": 10}
        plain = choose.by_item(self.closet, self.presets, MON, wx)
        item_id, rows = next((i, rs) for i, rs in plain.items() if len(rs) >= 3)
        other = next(it["id"] for s, it in rows[0]["outfit"].items.items() if s in ps.CLOTHES and it["id"] != item_id)
        moved = choose.by_item(self.closet, self.presets, MON, wx, worn={other: 1, item_id: 1})[item_id]
        flags = [any(it["id"] == other for it in r["outfit"].items.values()) for r in moved]
        self.assertEqual(flags, sorted(flags))               # 어제 입은 다른 옷이 든 조합은 모두 뒤쪽
        self.assertEqual(len(moved), len(rows))
        self.assertFalse(flags[0] and not all(flags))

    def test_hidden_outfits_are_not_built_and_old_dated_files_are_pruned(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = [Path(tmp) / n for n in ("1120_금_코디.json", "1120_금_코디_알림.txt", "1120_금_5안.png")]
            keep = [Path(tmp) / n for n in ("history.json", "메모.txt", "1206_일_코디.json")]
            for f in old + keep:
                f.write_text("[]", encoding="utf-8")
            stale = dt.datetime(2026, 11, 20).timestamp()
            for f in old + keep[:2]:
                os.utime(f, (stale, stale))
            fresh = dt.datetime(2026, 12, 6).timestamp()
            os.utime(keep[2], (fresh, fresh))
            payload = self.run_day(tmp, "2026-12-07")
            self.assertEqual(payload["outfits"], [])         # 페이지에 안 보이는 상황별 2안은 만들지 않음
            self.assertTrue(payload["by_item"])
            self.assertFalse(any(f.exists() for f in old))
            self.assertTrue(all(f.exists() for f in keep))


class TodayTest(unittest.TestCase):
    """저장된 조합을 그날 아침·저녁 기온에 맞춰(closet/dress.py) 보여 주고, 맞는지는 말로 적습니다(closet/degrees.py)."""

    COLD = {"day_feel": 1, "night_feel": -5, "day_rain": 0, "night_rain": 4, "high": 2, "low": -6}      # 12-19 예보
    MILD = {"day_feel": 9, "night_feel": 3, "day_rain": 14, "night_rain": 5, "high": 8, "low": 0}       # 12-23 예보. 사용자가 본 날
    SNAP = {"day_feel": -8.3, "night_feel": -12.4, "day_rain": 0, "night_rain": 0, "high": -5, "low": -12}  # 12-26 예보
    GOOD, INNER_DOWN, DOWN = "오늘 딱 좋아요", "outer-013", "outer-032"

    @classmethod
    def setUpClass(cls):
        cls.closet = data.real_only(data.load())
        cls.by_id = {it["id"]: it for it in cls.closet.items}
        cls.presets = ps.load(ps.PATH)

    def setUp(self):
        if self.presets is None:
            self.skipTest("프리셋 없음")

    def payload(self, wx, *outside):
        picker = choose.by_item(self.closet, self.presets, MON, wx, outside=outside)
        temp, rain = weather.conditions(weather.load_rules(), "commute", MON, wx, 50)
        spot = choose.spotlight(self.closet, picker, temp, rain, date=MON)
        return today.to_json(self.closet, MON, wx, [], picker=picker, source="preset", spot=spot, outside=outside)

    def test_clothes_on_hold_are_not_named_as_resting(self):
        """수선을 기다리는 옷은 날씨 때문에 빠진 것이 아니므로 찾아도 '오늘 맞는 조합 없음'으로 나오지 않습니다."""
        coat = dict(self.by_id["outer-021"])
        names = lambda it: [r["name"] for r in today.to_json(data.replace(self.closet, items=[it]), MON, self.COLD, [],
                                                            picker={"top-001": []}, source="preset")["resting"]]
        self.assertEqual(names(coat), [coat["name"]])
        self.assertEqual(names(dict(coat, on_hold="수선 전")), [])

    def test_morning_is_the_low_of_the_night_before_and_evening_the_middle_of_the_day(self):
        self.assertEqual(weather.outside(self.COLD, -4), [("아침", -4), ("저녁", -2)])
        self.assertEqual(weather.outside(self.COLD), [("저녁", -2)])
        self.assertEqual(weather.outside(WX), [])                    # 최고·최저를 못 받은 날

    def test_an_inner_down_nobody_needs_is_not_recommended(self):
        """사용자 12-23(아침 2℃, 저녁 4℃)의 부클 자켓: "그럼 왜나왔지? 이너다운이 빠져야하잖아 추천에서"."""
        rows = self.payload(self.MILD, ("아침", 2), ("저녁", 4))["by_item"]
        boucle = rows["outer-028"]
        self.assertGreaterEqual(len(boucle), 3)
        self.assertEqual({r["verdict"] for r in boucle}, {self.GOOD})
        self.assertNotIn(self.INNER_DOWN, [r["items"].get("mid") for r in boucle])

    def test_only_combos_that_fit_the_day_are_shown(self):
        """맞는 조합이 하나라도 있는 옷에는 맞는 것만. 12-23에는 거의 모든 옷에 맞는 조합이 있습니다."""
        rows = self.payload(self.MILD, ("아침", 2), ("저녁", 4))["by_item"]
        fits = {i: {r["verdict"] == self.GOOD for r in combos} for i, combos in rows.items()}
        self.assertNotIn({True, False}, fits.values())
        self.assertGreater(sum(ok == {True} for ok in fits.values()), .9 * len(rows))

    def test_only_garments_too_hot_for_the_day_lose_all_their_combos(self):
        """옷을 누르면 언제나 조합이 하나는 나옵니다. 목록에서 빠지는 것은 그 옷을 입으면 온종일 더운 몇 벌뿐입니다.
        최고, 최저, 낮·밤 체감, 비, 아침 기온은 12월 서울 예보와 그 밖의 계절."""
        for high, low, day, night, rain, morning in ((8, 0, 9, 3, 14, 2), (7, 4, 6, 3, 80, 2), (6, 2, 7, 2, 0, -1), (2, -1, 5, 0, 0, -6),
                                                     (3, -13, 1, -7, 0, -1), (-5, -12, -6, -12, 0, -13), (20, 10, 21, 10, 0, 9),
                                                     (27, 18, 27, 18, 0, 18), (32, 24, 33, 26, 0, 24)):
            wx = {"day_feel": day, "night_feel": night, "day_rain": rain, "night_rain": rain, "high": high, "low": low}
            plain = choose.by_item(self.closet, self.presets, MON, wx)
            fitted = choose.by_item(self.closet, self.presets, MON, wx, outside=weather.outside(wx, morning))
            self.assertLessEqual(set(fitted), set(plain), wx)
            self.assertLessEqual(len(plain) - len(fitted), .06 * len(plain), wx)
            self.assertTrue(all(1 <= len(rows) <= ps.ITEM_EACH for rows in fitted.values()), wx)
            for item_id, rows in fitted.items():
                self.assertTrue(all(item_id in {it["id"] for it in r["outfit"].items.values()} for r in rows), item_id)

    def test_nothing_hot_all_day_is_recommended(self):
        for wx, outside in ((self.MILD, (("아침", 2), ("저녁", 4))), (self.MILD, (("아침", 4), ("저녁", 6)))):
            says = {r["verdict"] for combos in self.payload(wx, *outside)["by_item"].values() for r in combos}
            self.assertIn(self.GOOD, says)
            self.assertNotIn("오늘은 더워요", says)

    def test_spotlight_fits_the_day(self):
        """'오늘의 한 벌'은 오늘 기온에 맞는 조합이 있는 옷부터. 최근에 나온 옷을 미루는 것보다 날씨가 먼저입니다."""
        picker = choose.by_item(self.closet, self.presets, MON, self.COLD, outside=(("아침", -4), ("저녁", -2)))
        first = choose.spotlight(self.closet, picker, -2, False, date=MON)["id"]
        self.assertEqual(min(r["outfit"].weather_gap for r in picker[first]), 0)
        for r in picker[first]:
            r["outfit"].weather_gap = 5
        self.assertNotEqual(choose.spotlight(self.closet, picker, -2, False, date=MON)["id"], first)
        for rows in picker.values():
            for r in rows:
                r["outfit"].weather_gap = 0 if r in picker[first] else 5
        yesterday = [{"date": (MON - dt.timedelta(days=1)).isoformat(), "id": first}]
        self.assertEqual(choose.spotlight(self.closet, picker, -2, False, yesterday, MON)["id"], first)

    def test_the_down_jacket_is_the_suggestion_on_the_coldest_day(self):
        """12-23까지 노스페이스 패딩은 격식 1로 적혀 어떤 날씨에도 나오지 않았습니다."""
        page = self.payload(self.SNAP, ("아침", -13), ("저녁", -9))
        self.assertEqual(page["spotlight"]["id"], self.DOWN)
        self.assertEqual({r["verdict"] for r in page["by_item"][self.DOWN]}, {self.GOOD})

    def test_combos_say_how_today_feels_in_words(self):
        """사용자 12-23: "이게 뭔소린지 이해가 안되네. 직관적이지가 않네". 조합에는 기온 범위와 +℃를 적지 않습니다."""
        snap = self.payload(self.COLD, ("아침", -13), ("저녁", -9))
        rows = [r for rs in snap["by_item"].values() for r in rs]
        self.assertTrue(any(r["note"] == "내복 바지를 입으면 딱 좋아요." for r in rows))
        for r in rows:
            self.assertIn(r["verdict"], (self.GOOD, "오늘은 추워요", "아침엔 추워요", "아침엔 조금 추워요", "오늘은 조금 추워요"))
            self.assertEqual(r["verdict"] == self.GOOD, r["note"] == "" and r["items"].get("outer") == self.DOWN)   # 이 추위에는 다운뿐
            self.assertNotIn("℃", r["verdict"] + r["note"])
            self.assertFalse({"plus", "until", "hot", "span_text"} & set(r))
        page = today.render_page(snap, self.COLD)
        for code in ("o.verdict", "o.note", "p.verdict", "p.note"):                          # 조합 창과 정한 코디
            self.assertIn(code, page)
        self.assertNotIn("'+'+", page)
        silent = self.payload(self.COLD)                                                    # 견줄 기온이 없는 날
        self.assertEqual({(r["verdict"], r["note"]) for rs in silent["by_item"].values() for r in rs}, {("", "")})

    def test_similar_days_in_a_row_show_different_combos(self):
        """12-23까지는 날씨가 비슷하면 옷마다 어제와 똑같은 조합이 나왔습니다. 전날들의 파일에서 보여 준 조합을 읽어 뒤로 미룹니다."""
        days = [MON + dt.timedelta(days=n) for n in range(3)]
        shown = []
        with tempfile.TemporaryDirectory() as tmp:
            for day in days:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(dc.main(["--date", day.isoformat(), "--out", tmp, "--no-png", "--day-feel", "7", "--night-feel", "1",
                                              "--day-rain", "0", "--night-rain", "0", "--high", "6", "--low", "-1", "--morning", "-1"]), 0)
                saved = json.loads((Path(tmp) / f"{records.file_stem(day)}.json").read_text(encoding="utf-8"))["by_item"]
                shown.append({i: [ps.look(r["items"]) for r in rows] for i, rows in saved.items()})
            again = records.shown_before(tmp, days[1])                    # 같은 날을 다시 만들어도 그날 것은 세지 않음
            self.assertEqual({n for looks in again.values() for n in looks.values()}, {1})
            self.assertEqual(records.shown_before(Path(tmp) / "없음", days[1]), {})
        for before, after in zip(shown, shown[1:]):
            self.assertEqual(set(after), set(before))
            plenty = [i for i in after if len(after[i]) > ps.FEWEST]            # 짝이 몇 벌뿐인 옷은 어제 것으로 채우므로 빼고 셈
            self.assertGreater(len(plenty), len(after) / 2)
            repeated = sum(look in before[i] for i in plenty for look in after[i])
            self.assertLess(repeated, .05 * sum(len(after[i]) for i in plenty))
            self.assertGreater(sum(map(len, after.values())), 5 * len(after))
            self.assertLess(sum(after[i][0] == before[i][0] for i in plenty), .2 * len(plenty))

    def test_garment_photos_carry_no_temperature(self):
        """사용자 12-23: "근데 쾌적 4도 이게 옷마다 나오는건 뭐지.. 잘 이해가안되네". 옷 한 벌의 기온은 무엇과 입느냐에 따라 달라집니다."""
        payload = self.payload(self.COLD, ("아침", -4), ("저녁", -2))
        self.assertFalse(any("comfort_text" in it for it in payload["catalog"].values()))
        page = today.render_page(payload, self.COLD)
        self.assertIn('class="spot"', page)
        self.assertNotIn("쾌적", page)

    def test_pages_carry_no_explanations(self):
        """사용자 12-23: "설명은 다 빼줘". 쓰는 법, 계산법, 기준을 적은 글을 두지 않습니다."""
        rows = choose.pick(self.closet, choose.plan(MON, self.COLD))
        pages = (today.render_page(self.payload(self.COLD, ("아침", -4), ("저녁", -2)), self.COLD),
                 today.render_page(today.to_json(self.closet, MON, self.COLD, rows), self.COLD),      # 옷 고르기가 없는 날
                 today.render_failure_page(MON, "날씨를 받지 못했습니다"))
        for page in pages:
            page = page[page.index("<body"):]                    # 머리말의 검색용 소개는 화면에 안 나옴
            for words in ("누르면", "넘어갑니다", "정하세요", "걸을 때", "틀릴 수", "점 이상", "예보 기준", "옷장에 없음", "<footer"):
                self.assertNotIn(words, page)

    def test_outfits_shown_without_the_picker_have_them_too(self):
        rows = choose.pick(self.closet, choose.plan(MON, self.COLD))
        payload = today.to_json(self.closet, MON, self.COLD, rows, outside=[("아침", -20)])
        page = today.render_page(payload, self.COLD)
        for o in payload["outfits"]:
            self.assertEqual((o["verdict"], o["note"]), ("오늘은 추워요", "내복 바지를 입어도 추워요."))
            self.assertIn(o["verdict"], page)
            self.assertIn(o["note"], page)

    def test_yesterdays_low_becomes_this_morning(self):
        def run(tmp, date, *extra):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dc.main(["--date", date, "--out", tmp, "--day-feel", "1", "--night-feel", "-5", "--day-rain", "0",
                                          "--night-rain", "0", "--no-png", *extra]), 0)
            day = dt.date.fromisoformat(date)
            saved = json.loads((Path(tmp) / f"{day:%m%d}_{labels.WEEKDAYS[day.weekday()]}_코디.json").read_text(encoding="utf-8"))
            self.assertTrue(any(r["verdict"] for rs in saved["by_item"].values() for r in rs))
            return saved["outside"]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run(tmp, "2026-12-18", "--high", "2", "--low", "-10"), [["저녁", -4]])     # 전날 파일이 없음
            self.assertEqual(run(tmp, "2026-12-19", "--high", "2", "--low", "-6"), [["아침", -10], ["저녁", -2]])
            self.assertEqual(run(tmp, "2026-12-19", "--high", "2", "--low", "-6", "--morning", "-7"), [["아침", -7], ["저녁", -2]])
