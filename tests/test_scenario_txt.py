import json
import tempfile
import unittest
from pathlib import Path

from dazedtl.translation import translation_file

from tools.scenario_txt.codec import extract, rebuild

SCRIPT = r"""\setgamedatatitle("港\n夜")

\text("人")
「風が
　吹く」
\endtext

\text("人")
（どこ
　かな）
\endtext
\text
……
\endtext
\text
朝だ。
\endtext""".replace("\n", "\r\n").encode("utf-8-sig")


class Scenario(unittest.TestCase):
    def setUp(self):
        self.doc, self.layout = extract(SCRIPT, "pier")
        self.rows = self.doc["lines"]

    def test_roundtrip_bytes(self):
        for raw in (SCRIPT, SCRIPT + b"\r\n"):
            doc, layout = extract(raw, "pier")
            self.assertEqual(len(doc["lines"]), 5)
            self.assertEqual(rebuild(raw, layout, doc), raw)
            for row in doc["lines"]:
                row["translation"] = row["source"]
            self.assertEqual(rebuild(raw, layout, doc), raw)

    def test_multiline_thought(self):
        self.assertEqual(self.rows[3]["source"], "どこかな")
        self.assertEqual(self.rows[3]["kind"], "narration")
        self.assertIsNone(self.rows[4]["speaker"])
        self.assertEqual(self.rows[2]["source"], "風が吹く")
        self.rows[3]["translation"] = "Где\nже?"
        self.assertIn("（Где\r\n　же?）", self.build().decode("utf-8-sig"))

    def build(self):
        return rebuild(SCRIPT, self.layout, self.doc)

    def test_unknown_inline_command(self):
        with self.assertRaisesRegex(ValueError, "pier:4"):
            extract(SCRIPT.replace("風".encode(), rb"\wait"), "pier")

    def test_reordered_ids(self):
        self.rows.reverse()
        with self.assertRaises(ValueError):
            self.build()
        self.rows.reverse()
        self.rows[2] = self.rows[1]
        with self.assertRaises(ValueError):
            self.build()

    def test_changed_source(self):
        with self.assertRaises(ValueError):
            rebuild(SCRIPT + b"\r\n", self.layout, self.doc)
        self.rows[-1]["source"] = "other"
        with self.assertRaises(ValueError):
            self.build()

    def test_preserve_title_separator(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "in.json"
            path.write_text(json.dumps(self.doc), encoding="utf-8")
            doc = translation_file.read(path)
            translation_file.units(doc["lines"])
            doc["lines"][0]["translation"] = "Порт"
            result = translation_file.document(doc["languages"], doc["lines"])
            data = rebuild(SCRIPT, self.layout, result)
            self.assertEqual(data, SCRIPT.replace("港".encode(), "Порт".encode()))

    def test_injection_and_overflow(self):
        for value in (r"\endtext", "a\nb\nc\nd", "a\n\nb", "a\r", "「a」"):
            self.rows[2]["translation"] = value
            with self.assertRaises(ValueError):
                self.build()
        self.rows[2]["translation"] = None
        self.rows[0]["translation"] = 'a")'
        with self.assertRaises(ValueError):
            self.build()

    def test_english_wrap(self):
        raw = SCRIPT.replace("風が\r\n　吹く".encode(), b"Cold\r\nwind")
        doc, _ = extract(raw, "pier", source="English")
        self.assertEqual(doc["lines"][2]["source"], "Cold wind")
