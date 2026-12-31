"""낮·밤 예보에서 오늘 기온과 비를 정하는 규칙(closet/weather.py, data/weather.yaml)."""
import datetime as dt
import json
import re
import shutil
import subprocess
import unittest
from itertools import product

from closet import data, weather
from closet.recommend import band_of
from closet.web import WEB

MON, SAT = dt.date(2026, 12, 7), dt.date(2026, 12, 5)
W = {"day_feel": 12, "night_feel": 4, "day_rain": 30, "night_rain": 80}


class ConditionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = weather.load_rules()

    def test_rules_file_has_the_three_rules(self):
        self.assertEqual(set(self.rules), {"commute", "evening", "weekend"})

    def test_weekday_commute_counts_day_or_night_rain(self):
        self.assertEqual(weather.conditions(self.rules, "commute", MON, W), (8.0, True))   # 낮 30%, 밤 80%
        dry = dict(W, night_rain=49)
        self.assertEqual(weather.conditions(self.rules, "commute", MON, dry), (8.0, False))
        self.assertEqual(weather.conditions(self.rules, "commute", MON, dict(dry, day_rain=50)), (8.0, True))

    def test_weekday_evening_uses_night_values(self):
        for tpo in ("social", "date"):
            self.assertEqual(weather.conditions(self.rules, tpo, MON, W), (4, True))
            self.assertEqual(weather.conditions(self.rules, tpo, MON, dict(W, night_rain=49, day_rain=90)), (4, False))

    def test_weekend_averages_and_any_rain(self):
        self.assertEqual(weather.conditions(self.rules, "social", SAT, W), (8.0, True))
        self.assertEqual(weather.conditions(self.rules, "date", SAT, dict(W, night_rain=0, day_rain=60)), (8.0, True))
        self.assertEqual(weather.conditions(self.rules, "date", SAT, dict(W, night_rain=10, day_rain=10)), (8.0, False))

    def test_average_is_rounded_to_one_decimal_and_threshold_is_inclusive(self):
        w = {"day_feel": 11, "night_feel": 4.2, "day_rain": 50, "night_rain": 0}
        self.assertEqual(weather.conditions(self.rules, "commute", MON, w), (7.6, True))
        self.assertEqual(weather.conditions(self.rules, "commute", MON, w, rain_probability=51), (7.6, False))

    def test_day_temp_rule(self):
        rules = {"commute": {"temp": "day", "rain": "day"}}
        self.assertEqual(weather.conditions(rules, "commute", MON, W), (12, False))

    def test_rain_chance_is_the_larger_value(self):
        self.assertEqual(weather.rain_chance(W), 80)
        self.assertEqual(weather.rain_chance(dict(W, day_rain=90)), 90)

    def test_open_meteo_max_is_day_and_min_is_night(self):
        payload = {"daily": {"apparent_temperature_max": [12], "apparent_temperature_min": [4],
                             "precipitation_probability_max": [70]}}
        w = weather.parse(payload)
        self.assertEqual(w, {"day_feel": 12, "night_feel": 4, "day_rain": 70, "night_rain": 70})
        self.assertEqual(weather.conditions(self.rules, "date", MON, w), (4, True))
        payload["daily"]["precipitation_probability_max"] = [None]
        self.assertEqual(weather.parse(payload)["day_rain"], 0)


class PageWeatherTest(unittest.TestCase):
    """옷장 페이지(web/template.html)는 날씨 규칙을 자바스크립트로 다시 적어 둡니다. 파이썬과 같은 답을 내는지 맞대어 봅니다."""

    def test_page_and_python_agree(self):
        if not shutil.which("node"):
            self.skipTest("node 없음")
        closet, rules = data.load(), weather.load_rules()
        bands, limit = closet.scoring["warmth_by_temp"], closet.scoring["rain_probability"]
        feels = list(product(range(-12, 33, 4), range(-14, 30, 3)))
        falls = list(product((0, limit - 1, limit, 80), (0, limit), (0, limit, 90), (0, limit - 1)))
        cases = [(tpo, date, f, falls[i % len(falls)]) for i, (f, tpo, date) in
                 enumerate(product(feels, closet.tpo, (MON, SAT)))]
        cases += [(tpo, date, (6, 5), fall) for tpo, date, fall in product(closet.tpo, (MON, SAT), falls)]
        want, asked = [], []
        for tpo, date, (day, night), (day_rain, night_rain, day_snow, night_snow) in cases:
            w = {"day_feel": day, "night_feel": night, "day_rain": day_rain, "night_rain": night_rain,
                 "day_snow": day_snow, "night_snow": night_snow}
            temp, rain = weather.conditions(rules, tpo, date, w, limit)
            want.append([bands[band_of(closet, temp)]["min_temp"], rain, weather.fall_word(w, limit)])
            asked.append([tpo, {"location": {"localIsoDate": date.isoformat(), "isBefore7PM": True}, "dailyForecast": [
                {"date": date.isoformat(),
                 "day": {"realFeelValue": day, "rainProbabilityValue": day_rain, "snowProbabilityValue": day_snow},
                 "night": {"realFeelValue": night, "rainProbabilityValue": night_rain, "snowProbabilityValue": night_snow}}]}])
        page = (WEB / "template.html").read_text(encoding="utf-8")
        code = "\n".join(re.search(rf"^function {name}\(.*?^}}$", page, re.M | re.S).group(0)
                         for name in ("bandFor", "wxRead", "wxWeekday", "wxConditions", "wxFall"))
        table = {"warmth_by_temp": bands, "weather": {"rules": rules, "rain_probability": limit}}
        script = f"""const DATA = {json.dumps(table)};
{code}
const asked = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(asked.map(([tpo, payload]) => {{
  const v = wxRead(payload), c = wxConditions(v, tpo);
  return [bandFor(c.feel), c.rain, wxFall(v)];
}})));"""
        run = subprocess.run(["node", "-e", script], input=json.dumps(asked), capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        wrong = [(case, py, js) for case, py, js in zip(cases, want, json.loads(run.stdout)) if py != js]
        self.assertEqual(wrong[:3], [], f"{len(wrong)}/{len(cases)}가지 날씨에서 페이지와 파이썬의 답이 다름")


if __name__ == "__main__":
    unittest.main()
