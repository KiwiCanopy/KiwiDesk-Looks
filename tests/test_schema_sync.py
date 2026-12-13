"""Tests for scripts/schema_sync.py. Run: python3 -m unittest discover tests"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import schema_sync  # noqa: E402

KEYS = {
    "source": "KiwiCanopy/KiwiDesk@v1.0.0 (kiwidesk look-schema)",
    "look_format": 5,
    "style": {
        "kiwishelf.thickness": {"number": [0, 200]},
        "kiwishelf.alignment": {"enum": ["start", "end"]},
        "border.glow": {"bool": True},
        "animations.duration": {"number": [0, 5000]},
    },
    "retired_style": {
        "animations.old": {"before": 3, "number": [0, 10]},
    },
    "retired_note": "kept",
    "colors": ["border.focused_color", "sticky.color"],
    "automatic_colors": ["sticky.color"],
    "tags": ["mono", "serif"],
}

SCHEMA = {
    "kiwidesk": "1.1.0",
    "look_format": 6,
    "style": {
        "border.glow": {"bool": True},
        "kiwishelf.alignment": {"enum": ["start", "center", "end"]},
        "kiwishelf.thickness": {"number": [20, None]},
        "animations.duration": {"number": [0, 5000]},
    },
    "colors": ["sticky.color", "border.focused_color"],
    "automatic_colors": ["sticky.color"],
}


def merged(schema=None, keys=None):
    return schema_sync.merge(keys or KEYS, schema or SCHEMA, "v1.1.0")


class MergeTests(unittest.TestCase):
    def test_changed_vocabulary_names_the_new_release(self):
        out, problems = merged()
        self.assertEqual(problems, [])
        self.assertEqual(out["look_format"], 6)
        self.assertEqual(out["style"]["border.glow"], {"bool": True})
        self.assertIn("@v1.1.0 ", out["source"])

    def test_gallery_fields_are_kept(self):
        out, _ = merged()
        for key in ("retired_style", "retired_note", "tags"):
            self.assertEqual(out[key], KEYS[key])

    def test_enum_takes_the_new_case(self):
        out, _ = merged()
        self.assertEqual(out["style"]["kiwishelf.alignment"],
                         {"enum": ["start", "end", "center"]})

    def test_enum_drops_a_gone_case(self):
        schema = json.loads(json.dumps(SCHEMA))
        schema["style"]["kiwishelf.alignment"] = {"enum": ["end"]}
        out, _ = schema_sync.merge(KEYS, schema, "v1.1.0")
        self.assertEqual(out["style"]["kiwishelf.alignment"],
                         {"enum": ["end"]})

    def test_enum_keeps_the_gallery_order(self):
        schema = json.loads(json.dumps(SCHEMA))
        schema["style"]["kiwishelf.alignment"] = {
            "enum": ["center", "end", "start"]}
        out, _ = schema_sync.merge(KEYS, schema, "v1.1.0")
        self.assertEqual(out["style"]["kiwishelf.alignment"],
                         {"enum": ["start", "end", "center"]})

    def test_number_range_never_narrows(self):
        out, _ = merged()
        self.assertEqual(out["style"]["kiwishelf.thickness"],
                         {"number": [0, 200]})

    def test_number_range_widens_to_the_app(self):
        schema = json.loads(json.dumps(SCHEMA))
        schema["style"]["kiwishelf.thickness"] = {"number": [-5, 400]}
        out, _ = merged(schema)
        self.assertEqual(out["style"]["kiwishelf.thickness"],
                         {"number": [-5, 400]})

    def test_new_open_number_takes_the_default_caps(self):
        schema = json.loads(json.dumps(SCHEMA))
        schema["style"]["kiwishelf.item_gap"] = {"number": [None, None]}
        schema["style"]["kiwishelf.glyph"] = {"number": [2, None]}
        out, _ = merged(schema)
        self.assertEqual(out["style"]["kiwishelf.item_gap"],
                         {"number": list(schema_sync.NEW_NUMBER)})
        self.assertEqual(out["style"]["kiwishelf.glyph"],
                         {"number": [2, schema_sync.NEW_NUMBER[1]]})

    def test_kind_change_takes_the_app_rule(self):
        schema = json.loads(json.dumps(SCHEMA))
        schema["style"]["border.glow"] = {"number": [0, 1]}
        out, _ = merged(schema)
        self.assertEqual(out["style"]["border.glow"], {"number": [0, 1]})

    def test_order_keeps_the_file_and_appends_new_paths(self):
        schema = json.loads(json.dumps(SCHEMA))
        schema["style"]["app_bar.edge"] = {"enum": ["top"]}
        out, _ = merged(schema)
        self.assertEqual(list(out["style"]), [
            "kiwishelf.thickness", "kiwishelf.alignment", "border.glow",
            "animations.duration", "app_bar.edge"])
        self.assertEqual(out["colors"], KEYS["colors"])

    def test_vanished_path_without_retired_entry_is_a_problem(self):
        schema = json.loads(json.dumps(SCHEMA))
        del schema["style"]["animations.duration"]
        out, problems = merged(schema)
        self.assertNotIn("animations.duration", out["style"])
        self.assertEqual(len(problems), 1)
        self.assertIn("animations.duration", problems[0])

    def test_vanished_path_with_retired_entry_is_no_problem(self):
        keys = json.loads(json.dumps(KEYS))
        keys["retired_style"]["animations.duration"] = {
            "before": 6, "number": [0, 5000]}
        schema = json.loads(json.dumps(SCHEMA))
        del schema["style"]["animations.duration"]
        _, problems = merged(schema, keys)
        self.assertEqual(problems, [])

    def test_vanished_colour_is_a_problem(self):
        schema = json.loads(json.dumps(SCHEMA))
        schema["colors"] = ["sticky.color"]
        out, problems = merged(schema)
        self.assertEqual(out["colors"], ["sticky.color"])
        self.assertTrue(any("border.focused_color" in p for p in problems))

    def test_automatic_colours_follow_the_app(self):
        schema = json.loads(json.dumps(SCHEMA))
        schema["automatic_colors"] = ["sticky.color", "border.focused_color"]
        out, _ = merged(schema)
        self.assertEqual(out["automatic_colors"],
                         ["sticky.color", "border.focused_color"])


class FileTests(unittest.TestCase):
    def test_dump_round_trips_the_real_file(self):
        text = (ROOT / "schema" / "keys.json").read_text()
        self.assertEqual(schema_sync.dump(json.loads(text)), text)

    def test_main_writes_keys_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            keys = Path(tmp) / "keys.json"
            schema = Path(tmp) / "schema.json"
            report = Path(tmp) / "problems.md"
            keys.write_text(schema_sync.dump(KEYS))
            trimmed = json.loads(json.dumps(SCHEMA))
            del trimmed["style"]["animations.duration"]
            schema.write_text(json.dumps(trimmed))
            code = schema_sync.main(
                [str(keys), str(schema), "v1.1.0", str(report)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(keys.read_text())["look_format"], 6)
            self.assertIn("animations.duration", report.read_text())

    def test_unchanged_vocabulary_keeps_the_source_and_file(self):
        out, _ = merged()
        with tempfile.TemporaryDirectory() as tmp:
            keys = Path(tmp) / "keys.json"
            schema = Path(tmp) / "schema.json"
            # Same content as dump() would give, laid out differently:
            # a no-op sync must not even rewrite the layout.
            text = json.dumps(out, indent=4) + "\n"
            keys.write_text(text)
            schema.write_text(json.dumps(SCHEMA))
            code = schema_sync.main([str(keys), str(schema), "v1.2.0"])
            self.assertEqual(code, 0)
            self.assertEqual(keys.read_text(), text)
        again, problems = schema_sync.merge(out, SCHEMA, "v1.2.0")
        self.assertEqual(problems, [])
        self.assertEqual(again, out)
        self.assertIn("@v1.1.0 ", again["source"])

    def test_main_refuses_a_non_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            keys = Path(tmp) / "keys.json"
            keys.write_text(schema_sync.dump(KEYS))
            code = schema_sync.main(
                [str(keys), str(keys), "main; rm -rf /"])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(keys.read_text()), KEYS)

    def test_usage_probe(self):
        self.assertEqual(schema_sync.main(
            ["--probe", "usage: kiwidesk look-schema\n"]), 0)
        self.assertEqual(schema_sync.main(
            ["--probe", "error: KiwiDesk is not running\n"]), 3)


if __name__ == "__main__":
    unittest.main()
