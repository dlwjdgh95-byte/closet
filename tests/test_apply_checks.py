"""착용 체크 반영 도구 테스트: python3 -m unittest tests.test_apply_checks"""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_spec = importlib.util.spec_from_file_location(
    "apply_checks", Path(__file__).resolve().parent.parent / "scripts" / "apply_checks.py")
apply_checks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(apply_checks)

WARDROBE = (
    "items:\n"
    "  - id: top-900\n    slot: top\n    category: shirt\n    fit: regular\n"
    "    tuck: prefer\n    warmth: 2\n    photo: clothes/a.webp\n\n"
    "  - id: top-901\n    slot: top\n    category: shirt\n    fit: regular\n"
    "    fits_now: unchecked\n    warmth: 2\n    photo: clothes/b.webp\n\n"
    "  - id: top-902\n    slot: top\n    category: shirt\n    fit: regular\n"
    "    tuck: never\n    warmth: 2\n    photo: clothes/c.webp\n\n"
    "  - id: bottom-900\n    slot: bottom\n    category: chino\n    fit: regular\n"
    "    fits_now: tight\n    warmth: 2\n    photo: clothes/d.webp\n\n"
    "  - id: shoes-900\n    slot: shoes\n    category: sneakers\n    fit: regular\n"
    "    warmth: 1\n    photo: clothes/e.webp\n"
)


class ApplyTest(unittest.TestCase):
    def test_empty_checks_change_nothing(self):
        out, lines, warns = apply_checks.apply({}, WARDROBE)
        self.assertEqual((out, lines, warns), (WARDROBE, [], []))

    def test_items_without_a_check_are_untouched(self):
        out, lines, _ = apply_checks.apply({"top-900": {"fit": "tight"}}, WARDROBE)
        self.assertEqual(len(lines), 1)
        for other in ("top-901", "top-902", "bottom-900", "shoes-900"):
            block = lambda t: t.split(f"  - id: {other}\n")[1].split("  - id: ")[0]
            self.assertEqual(block(out), block(WARDROBE))
        self.assertIn("    tuck: prefer\n", out)            # fit만 있는 체크는 tuck을 건드리지 않음

    def test_ok_removes_fits_now_including_unchecked(self):
        out, lines, _ = apply_checks.apply({"top-901": {"fit": "ok"}, "bottom-900": {"fit": "ok"}}, WARDROBE)
        self.assertNotIn("fits_now", out)
        self.assertEqual(len(lines), 2)

    def test_tight_and_no(self):
        out, _, _ = apply_checks.apply({"top-901": {"fit": "tight"}, "top-900": {"fit": "no"}}, WARDROBE)
        self.assertIn("    fit: regular\n    fits_now: tight\n    warmth: 2\n    photo: clothes/b.webp", out)
        self.assertIn("    fit: regular\n    fits_now: too_small\n    tuck: prefer\n", out)
        self.assertEqual(out.count("fits_now: unchecked"), 0)

    def test_missing_fit_key_leaves_fits_now(self):
        out, lines, _ = apply_checks.apply({"top-901": {"tuck": True}}, WARDROBE)
        self.assertIn("fits_now: unchecked", out)
        self.assertEqual(len(lines), 1)

    def test_tuck_true_and_false(self):
        out, _, _ = apply_checks.apply({"top-901": {"tuck": True}}, WARDROBE)
        self.assertIn("    tuck: prefer\n    warmth: 2\n    photo: clothes/b.webp", out)
        back, _, _ = apply_checks.apply({"top-900": {"tuck": False}}, WARDROBE)
        self.assertNotIn("tuck: prefer", back)
        again, lines, _ = apply_checks.apply({"top-900": {"tuck": True}}, WARDROBE)
        self.assertEqual((again, lines), (WARDROBE, []))      # 이미 같은 값이면 변경 없음

    def test_tuck_ignored_for_never_and_non_shirts(self):
        out, lines, warns = apply_checks.apply(
            {"top-902": {"tuck": True}, "bottom-900": {"tuck": True}}, WARDROBE)
        self.assertEqual((out, lines), (WARDROBE, []))
        self.assertEqual(len(warns), 2)

    def test_unknown_id_warns(self):
        out, lines, warns = apply_checks.apply({"top-999": {"fit": "no"}}, WARDROBE)
        self.assertEqual((out, lines), (WARDROBE, []))
        self.assertEqual(len(warns), 1)
        self.assertIn("top-999", warns[0])

    def test_bad_fit_value_warns_and_keeps(self):
        out, _, warns = apply_checks.apply({"bottom-900": {"fit": "huge"}}, WARDROBE)
        self.assertEqual(out, WARDROBE)
        self.assertEqual(len(warns), 1)


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.wardrobe = root / "wardrobe.yaml"
        self.wardrobe.write_text(WARDROBE, encoding="utf-8")
        self.folder = root / "checks"
        self.folder.mkdir()
        patcher = mock.patch.object(apply_checks, "WARDROBE", self.wardrobe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = apply_checks.main([str(a) for a in argv])
        return code, out.getvalue()

    def test_empty_folder_exits_1_and_touches_nothing(self):
        code, _ = self.run_main(self.folder, "--write")
        self.assertEqual(code, 1)
        self.assertEqual(self.wardrobe.read_text(encoding="utf-8"), WARDROBE)
        self.assertFalse(self.wardrobe.with_name("wardrobe.yaml.bak").exists())

    def test_only_unreadable_json_exits_1_and_touches_nothing(self):
        (self.folder / "top-900.json").write_text("{nope", encoding="utf-8")
        code, out = self.run_main(self.folder, "--write")
        self.assertEqual(code, 1)
        self.assertIn("top-900", out)
        self.assertEqual(self.wardrobe.read_text(encoding="utf-8"), WARDROBE)
        self.assertFalse(self.wardrobe.with_name("wardrobe.yaml.bak").exists())

    def test_preview_does_not_write(self):
        (self.folder / "bottom-900.json").write_text(json.dumps({"fit": "ok"}), encoding="utf-8")
        code, out = self.run_main(self.folder)
        self.assertEqual(code, 0)
        self.assertIn("bottom-900", out)
        self.assertEqual(self.wardrobe.read_text(encoding="utf-8"), WARDROBE)

    def test_write_keeps_backup_and_only_changes_given_items(self):
        (self.folder / "bottom-900.json").write_text(json.dumps({"fit": "ok"}), encoding="utf-8")
        code, _ = self.run_main(self.folder, "--write")
        self.assertEqual(code, 0)
        bak = self.wardrobe.with_name("wardrobe.yaml.bak")
        self.assertEqual(bak.read_text(encoding="utf-8"), WARDROBE)
        new = self.wardrobe.read_text(encoding="utf-8")
        self.assertEqual(new, WARDROBE.replace("    fits_now: tight\n", ""))   # 나머지 옷은 그대로

    def test_broken_json_is_a_warning_not_a_crash(self):
        (self.folder / "top-900.json").write_text("{nope", encoding="utf-8")
        (self.folder / "top-901.json").write_text(json.dumps({"fit": "no"}), encoding="utf-8")
        code, out = self.run_main(self.folder)
        self.assertEqual(code, 0)
        self.assertIn("top-900", out)


if __name__ == "__main__":
    unittest.main()
