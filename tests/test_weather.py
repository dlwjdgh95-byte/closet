"""낮·밤 예보에서 오늘 기온과 비를 정하는 규칙(closet/weather.py, data/weather.yaml)."""
import datetime as dt
import unittest

from closet import weather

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


if __name__ == "__main__":
    unittest.main()
