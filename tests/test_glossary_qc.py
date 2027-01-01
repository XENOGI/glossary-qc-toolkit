import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from glossary_qc import Entry, InputError, compare, load_glossary, parse_entry, validate


ROOT = Path(__file__).resolve().parents[1]


class GlossaryTests(unittest.TestCase):
    def test_synthetic_patch(self):
        result = compare(
            load_glossary(ROOT / "examples/master.csv"),
            load_glossary(ROOT / "examples/incoming.json"),
        )
        self.assertEqual(result["summary"], {
            "NEW": 1, "UPDATED": 1, "CONFLICT": 1, "UNCHANGED": 1, "MASTER_ONLY": 1,
        })
        conflict = next(x for x in result["patch"] if x["status"] == "CONFLICT")
        self.assertEqual(conflict["master_candidates"][0]["english"], "Skystone")
        self.assertEqual(conflict["incoming_candidates"][0]["english"], "Sky Stone")
        self.assertEqual(result["incoming_validation"]["issues"][0]["type"], "DUPLICATE")

    def test_unicode_equivalence(self):
        old = parse_entry({"original": "\uac00", "english": "Moon Shrine", "category": "place"}, "old")
        new = parse_entry({"original": "\u1100\u1161", "english": "  Moon  Shrine ", "category": "PLACE"}, "new")
        self.assertEqual(compare([old], [new])["summary"]["UNCHANGED"], 1)

    def test_duplicate_and_conflict(self):
        entry = Entry("山", "Mountain", "Place")
        other = Entry("山", "Peak", "Place")
        self.assertEqual(validate([entry, entry])["issues"][0]["type"], "DUPLICATE")
        result = compare([entry, other], [])
        self.assertEqual(result["summary"]["CONFLICT"], 1)
        self.assertEqual(len(result["patch"][0]["master_candidates"]), 2)

    def test_ambiguous_incoming_no_automatic_add(self):
        result = compare([], [Entry("山", "A", "Place"), Entry("山", "B", "Place")])
        self.assertEqual(result["summary"]["CONFLICT"], 1)
        self.assertEqual(result["summary"]["NEW"], 0)

    def test_blank_note_does_not_erase(self):
        old = Entry("月", "Moon", "Item", "Preserve this")
        result = compare([old], [Entry("月", "Moon", "Item")])
        self.assertEqual(result["summary"]["UNCHANGED"], 1)
        self.assertEqual(result["patch"], [])

    def test_categories_can_distinguish_terms(self):
        entries = [Entry("月", "Moon", "Person"), Entry("月", "Lunar Disc", "Item")]
        report = validate(entries)
        self.assertEqual(report["unique_keys"], 2)
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["cross_category_terms"], [{"original": "月", "categories": ["Item", "Person"]}])

    def test_csv_bom_and_quoted_field(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "file.csv"
            with p.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["ORIGINAL", "English", "Category", "Notes"])
                writer.writerow(["山", "Mountain", "Place", "line one, comma\nline two"])
            self.assertEqual(load_glossary(p), [Entry("山", "Mountain", "Place", "line one, comma\nline two")])

    def test_invalid_category_and_unknown_field(self):
        for entry in (
            {"original": "山", "english": "Mountain", "category": "Invalid"},
            {"original": "山", "english": "Mountain", "category": "Place", "extra": ""},
        ):
            with self.assertRaises(InputError):
                parse_entry(entry, "test")

    def test_malformed_json_and_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "file.json"
            for content in ("{}", '[{"original":"山","original":"月","english":"Moon","category":"Other"}]', "["):
                path.write_text(content, encoding="utf-8")
                with self.assertRaises(InputError):
                    load_glossary(path)

    def test_empty_csv_valid_with_header(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "file.csv"
            path.write_text("original,english,category\n", encoding="utf-8")
            self.assertEqual(load_glossary(path), [])

    def test_cli_output_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            master = ROOT / "examples/master.csv"
            incoming = ROOT / "examples/incoming.json"
            original_bytes = master.read_bytes()
            output = Path(temp) / "report.json"
            cmd = [sys.executable, "-m", "glossary_qc", "compare", str(master), str(incoming), "-o", str(output)]
            result = subprocess.run(cmd, cwd=ROOT, capture_output=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            report_bytes = output.read_bytes()
            self.assertEqual(json.loads(report_bytes)["summary"]["CONFLICT"], 1)
            self.assertIn("月影城".encode(), report_bytes)
            result = subprocess.run(cmd, cwd=ROOT, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(output.read_bytes(), report_bytes)
            self.assertEqual(master.read_bytes(), original_bytes)

    def test_cli_refuses_master_as_output(self):
        with tempfile.TemporaryDirectory() as temp:
            master = Path(temp) / "master.csv"
            original = "original,english,category\n山,Mountain,Place\n".encode()
            master.write_bytes(original)
            result = subprocess.run(
                [sys.executable, "-m", "glossary_qc", "validate", str(master), "-o", str(master)],
                cwd=ROOT, capture_output=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(master.read_bytes(), original)

    def test_cli_review_status(self):
        result = subprocess.run(
            [sys.executable, "-m", "glossary_qc", "validate", "examples/master.csv"],
            cwd=ROOT, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["issues"], [])


if __name__ == "__main__":
    unittest.main()
