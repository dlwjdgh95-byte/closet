"""데이터 검증 테스트. 임시 폴더에 최소 옷장을 만들어 쓰고 실제 옷장 상태에는 기대지 않습니다."""
import copy
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from closet import data

REAL_DATA = data.DATA_DIR
COPIED = ("colors.yaml", "moods.yaml", "tpo.yaml", "scoring.yaml", "fabrics.yaml", "brands.yaml", "weather.yaml")

REAL_TOP = {
    "id": "top-001", "name": "흰 셔츠", "slot": "top", "category": "shirt", "brand": "uniqlo",
    "color": {"primary": "white", "tone": "light"}, "formality": 3, "fit": "regular", "warmth": 2,
    "pattern": "solid", "material": "cotton", "fabric": {"weave": "oxford", "weight": 2},
    "photo": "clothes/top-001.webp", "source": {"photo": "own", "label": "label"},
    "label": {"made_in": "중국", "composition": {"shell": {"cotton": 100}}},
}
SAMPLE_BOTTOM = {
    "id": "bottom-001", "name": "샘플 치노", "slot": "bottom", "category": "chino", "brand": "uniqlo",
    "color": {"primary": "gray", "tone": "medium"}, "formality": 3, "fit": "regular", "warmth": 2,
    "pattern": "solid", "material": "cotton",
}


class ValidateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data_dir = self.tmp / "data"
        self.assets = self.tmp / "assets"
        self.data_dir.mkdir()
        (self.assets / "clothes").mkdir(parents=True)
        for name in COPIED:
            shutil.copy(REAL_DATA / name, self.data_dir / name)

    def check(self, *items, photos=None):
        """옷 목록으로 wardrobe.yaml을 쓰고 validate 결과를 돌려줍니다. photos 생략 시 옷이 가리키는 사진을 만듭니다."""
        items = [copy.deepcopy(it) for it in items]
        (self.data_dir / "wardrobe.yaml").write_text(
            yaml.safe_dump({"items": items}, allow_unicode=True, sort_keys=False), encoding="utf-8")
        for old in (self.assets / "clothes").glob("*"):
            old.unlink()
        for p in photos if photos is not None else [it["photo"] for it in items if it.get("photo")]:
            (self.assets / p).parent.mkdir(parents=True, exist_ok=True)
            (self.assets / p).write_bytes(b"x")
        return data.validate(self.data_dir, assets_dir=self.assets)

    def top(self, **changes):
        it = copy.deepcopy(REAL_TOP)
        for k, v in changes.items():
            if v is None:
                it.pop(k, None)
            else:
                it[k] = v
        return it

    def assertError(self, errors, text):
        self.assertTrue(any(text in e for e in errors), f"{text!r} not in {errors}")

    def test_minimal_closet_is_valid(self):
        self.assertEqual(self.check(REAL_TOP, SAMPLE_BOTTOM), [])

    def test_sample_item_needs_no_source_or_fabric(self):
        self.assertEqual(self.check(SAMPLE_BOTTOM), [])

    def test_real_item_requires_source_and_fabric(self):
        errors = self.check(self.top(source=None, fabric=None))
        self.assertError(errors, "source 누락")
        self.assertError(errors, "fabric 누락")

    def test_source_values(self):
        self.assertError(self.check(self.top(source={"photo": "camera", "label": "label"})), "source.photo")
        self.assertError(self.check(self.top(source={"photo": "own", "label": "guess"})), "source.label")
        self.assertError(self.check(self.top(source={"photo": "own"})), "source.label")
        self.assertError(self.check(self.top(source={"photo": "own", "label": "label", "unverified": ["color"]})),
                         "source.unverified")
        self.assertError(self.check(self.top(source={"photo": "own", "label": "label", "extra": 1})), "source에 알 수 없는 칸")
        self.assertError(self.check(self.top(source="own")), "source")
        ok = self.top(source={"photo": "online", "label": "none", "unverified": ["made_in", "composition"]})
        self.assertEqual(self.check(ok), [])

    def test_id_format_and_prefix(self):
        self.assertError(self.check(self.top(id="shirt-1", photo=None, source=None, fabric=None)), "id 형식")
        self.assertError(self.check(self.top(id="bottom-001")), "접두어")   # slot top인데 bottom-
        acc = {"id": "acc-001", "name": "모자", "slot": "accessory", "category": "cap", "mood_override": ["minimal"],
               "color": {"primary": "black", "tone": "dark"}, "formality": 2, "pattern": "solid", "material": "cotton"}
        self.assertEqual(self.check(acc), [])
        self.assertError(self.check(dict(acc, id="accessory-001")), "접두어")

    def test_unknown_top_level_key(self):
        self.assertError(self.check(self.top(colour="red")), "알 수 없는 칸 colour")

    def test_unknown_category(self):
        self.assertError(self.check(self.top(category="spaceship")), "category")

    def test_fiber_alias_is_rejected(self):
        label = {"made_in": "중국", "composition": {"shell": {"cotton": 90, "elastane": 10}}}
        self.assertError(self.check(self.top(label=label)), "elastane")
        label = {"made_in": "중국", "composition": {"shell": {"polyamide": 100}}}
        self.assertError(self.check(self.top(label=label)), "nylon")

    def test_unknown_composition_part(self):
        label = {"made_in": "중국", "composition": {"lining_sleeve": {"polyester": 100}}}
        self.assertError(self.check(self.top(label=label)), "lining_sleeve")

    def test_made_in_must_be_korean(self):
        self.assertError(self.check(self.top(label={"made_in": "China"})), "made_in")
        self.assertEqual(self.check(self.top(label={"made_in": "중국"})), [])

    def test_composition_text_value_does_not_crash(self):
        label = {"composition": {"shell": {"cotton": "많이", "wool": None}}}
        self.assertError(self.check(self.top(label=label)), "composition")
        self.assertError(self.check(self.top(label={"composition": {"shell": "cotton 100"}})), "composition")
        self.assertError(self.check(self.top(label={"composition": {"shell": {"cotton": True}}})), "composition")
        self.assertError(self.check(self.top(label={"composition": {"shell": {}}})), "composition")

    def test_mid_only_must_be_bool(self):
        vest = {"id": "outer-001", "name": "베스트", "slot": "outer", "category": "vest", "brand": "uniqlo",
                "color": {"primary": "gray", "tone": "medium"}, "formality": 3, "fit": "regular", "warmth": 3,
                "pattern": "solid", "material": "wool"}
        self.assertEqual(self.check(dict(vest, mid_only=True)), [])
        self.assertError(self.check(dict(vest, mid_only="yes")), "mid_only")

    def test_orphan_photo_is_reported(self):
        errors = self.check(REAL_TOP, photos=["clothes/top-001.webp", "clothes/old-leftover.webp"])
        self.assertError(errors, "old-leftover.webp")
        self.assertEqual(len([e for e in errors if "top-001.webp" in e]), 0)

    def test_missing_photo_file_is_reported(self):
        self.assertError(self.check(REAL_TOP, photos=[]), "top-001.webp 사진이 없음")

    def test_fits_now_unchecked_allowed(self):
        self.assertEqual(self.check(self.top(fits_now="unchecked")), [])
        self.assertError(self.check(self.top(fits_now="huge")), "fits_now")


class RealOnlyTest(unittest.TestCase):
    def test_real_only_drops_samples_and_keeps_original(self):
        closet = data.Closet(items=[dict(REAL_TOP), dict(SAMPLE_BOTTOM)], brands={}, moods={}, mood_pairs={},
                             colors={}, fabrics={}, tpo={}, scoring={})
        real = data.real_only(closet)
        self.assertEqual([it["id"] for it in real.items], ["top-001"])
        self.assertEqual(len(closet.items), 2)
        self.assertIsNot(real, closet)


class LabelsTest(unittest.TestCase):
    def test_kind_covers_template_and_build_check(self):
        import re
        from closet import labels
        root = Path(__file__).resolve().parent.parent
        tpl = (root / "web" / "template.html").read_text(encoding="utf-8")
        for k, v in re.findall(r'(\w+): "([^"]+)"', re.search(r"const KIND = \{(.*?)\};", tpl, re.S).group(1)):
            self.assertEqual(labels.KIND.get(k), v, k)
        bc = (root / "scripts" / "build_check.py").read_text(encoding="utf-8")
        for k, v in re.findall(r'"(\w+)": "([^"]+)"', re.search(r"KIND = \{(.*?)\n\}", bc, re.S).group(1)):
            self.assertEqual(labels.KIND.get(k), v, k)

    def test_kind_and_tag(self):
        from closet import labels
        brands = {"aspesi": {"name": "aspesi"}}
        self.assertEqual(labels.kind({"category": "jacket"}), "자켓")
        self.assertEqual(labels.kind({"category": "unknown"}), "unknown")
        self.assertEqual(labels.tag({"category": "jacket", "brand": "aspesi"}, brands), "자켓: aspesi")
        self.assertEqual(labels.tag({"category": "cap"}, brands), "모자")


class CliAndSyncTest(unittest.TestCase):
    def test_n_must_be_between_1_and_50(self):
        import contextlib
        import io
        from closet import __main__ as cli
        for bad in ("0", "51", "-3", "abc"):
            with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
                cli.main(["--tpo", "commute", "--temp", "10", "-n", bad])
            self.assertEqual(cm.exception.code, 2, bad)

    def test_sync_stops_at_first_failure(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "sync", Path(__file__).resolve().parent.parent / "scripts" / "sync.py")
        sync = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sync)
        calls = []

        class Result:
            def __init__(self, code):
                self.returncode = code

        def runner(cmd, cwd=None):
            calls.append(Path(cmd[1]).name)
            return Result(1 if cmd[1].endswith("build_check.py") else 0)

        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(sync.run_steps(runner=runner), 1)
        self.assertEqual(calls, ["validate.py", "build_check.py"])      # build_page는 실행되지 않음
        self.assertNotIn("다시 게시", out.getvalue())
        calls.clear()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(sync.run_steps(runner=lambda c, cwd=None: (calls.append(Path(c[1]).name), Result(0))[1]), 0)
        self.assertEqual(calls, ["validate.py", "build_check.py", "build_page.py"])
        self.assertIn("다시 게시", out.getvalue())


if __name__ == "__main__":
    unittest.main()
