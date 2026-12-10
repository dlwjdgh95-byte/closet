"""CLI(closet/__main__.py)와 페이지 빌드(scripts/build_page.py)가 실제 옷만 쓰는지."""
import contextlib
import importlib.util
import io
import json
import unittest
from pathlib import Path

from closet import __main__ as cli
from closet import data, weather

ROOT = Path(__file__).resolve().parent.parent


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cli.main(list(argv))
    return out.getvalue()


class CliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = {it["id"] for it in data.load().items if not it.get("photo")}

    def test_default_uses_real_clothes_only(self):
        outfits = json.loads(run("--tpo", "commute", "--temp", "14", "-n", "5", "--json"))
        self.assertEqual(len(outfits), 5)
        ids = {i for o in outfits for i in o["items"].values()}
        self.assertFalse(ids & self.sample)
        self.assertNotIn("shoes", {s for o in outfits for s in o["items"]})

    def test_with_samples_restores_the_old_behaviour(self):
        outfits = json.loads(run("--tpo", "commute", "--temp", "14", "-n", "5", "--json", "--with-samples"))
        self.assertTrue(all("shoes" in o["items"] for o in outfits))
        self.assertTrue({o["items"]["shoes"] for o in outfits} <= self.sample)

    def test_open_meteo_path_goes_through_conditions(self):
        rules = weather.load_rules()
        payload = {"daily": {"apparent_temperature_max": [12], "apparent_temperature_min": [4],
                             "precipitation_probability_max": [60]}}
        import datetime as dt
        w = weather.parse(payload)
        self.assertEqual(weather.conditions(rules, "commute", dt.date(2026, 12, 7), w), (8.0, True))


class BuildPageTest(unittest.TestCase):
    def test_payload_carries_rules_and_no_sample_items(self):
        spec = importlib.util.spec_from_file_location("build_page", ROOT / "scripts" / "build_page.py")
        bp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bp)
        page = bp.build()
        blob = page[page.index('{"tpo"'):]
        payload = json.JSONDecoder().raw_decode(blob.replace("<\\/", "</"))[0]
        self.assertEqual(payload["weather"]["rules"], weather.load_rules())
        self.assertTrue(all(it.get("photo") for it in payload["items"].values()))


if __name__ == "__main__":
    unittest.main()
