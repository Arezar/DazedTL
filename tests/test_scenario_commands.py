import json
import tempfile
import unittest
from pathlib import Path

from dazedtl.translation import translation_file

from tools.scenario_txt.codec import extract, rebuild
from tools.scenario_txt.collection import prepare, restore


def script(*lines):
    return "\r\n".join(lines).encode("utf-8-sig")


class Commands(unittest.TestCase):
    def test_interleaved(self):
        raw = script(
            r'\setgamedatatitle("Day")',
            r"\text",
            "Long walk",
            r"\endtext",
            r'\dlg("Go||Home|Now")',
            r'\setgamedatatitle("Night\nSky")',
            r'\sel("Yes","No","Yes")',
        )
        doc, layout = extract(raw, "scene", source="English")
        self.assertEqual(rebuild(raw, layout, doc), raw)
        rows = doc["lines"]
        self.assertEqual(
            [r["source"] for r in rows],
            [
                "Day",
                "Long walk",
                "Go",
                "Home",
                "Now",
                "Night",
                "Sky",
                "Yes",
                "No",
                "Yes",
            ],
        )
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        for r in rows:
            if r["kind"] == "ui":
                self.assertEqual(r["max_lines"], 1)
        for row, value in zip(
            rows,
            [
                "День",
                "Долго\nшли",
                "Иди",
                "домой",
                "сейчас",
                "Ночь",
                "Небо",
                "Да",
                "Нет",
                "Ага",
            ],
            strict=True,
        ):
            row["translation"] = value
        exported = translation_file.document(doc["languages"], rows)
        again, _ = extract(rebuild(raw, layout, exported), "scene", source="English")
        self.assertEqual(
            [r["id"] for r in again["lines"]],
            [r["id"] for r in rows],
        )
        self.assertEqual(
            rebuild(raw, layout, exported),
            script(
                r'\setgamedatatitle("День")',
                r"\text",
                "Долго",
                "шли",
                r"\endtext",
                r'\dlg("Иди||домой|сейчас")',
                r'\setgamedatatitle("Ночь\nНебо")',
                r'\sel("Да","Нет","Ага")',
            ),
        )

    def test_standalone(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            src, out, copy = (base / x for x in ("src", "out", "copy"))
            src.mkdir()
            (src / "a.txt").write_bytes(script(r'\dlg("Hello")'))
            (src / "b.txt").write_bytes(script(r'\sel("A","B")'))
            summary = prepare(src, out)
            self.assertEqual(summary["lines"], 3)
            preview = (out / "preview.html").read_text(encoding="utf-8")
            self.assertIn("A<hr>B", preview)
            result = translation_file.read(out / "manual.json")
            translation_file.units(result["lines"])
            result["lines"][0]["translation"] = "Привет"
            restore(
                src,
                json.loads((out / "layout.json").read_text(encoding="utf-8")),
                translation_file.document(result["languages"], result["lines"]),
                copy,
            )
            self.assertEqual((copy / "a.txt").read_bytes(), script(r'\dlg("Привет")'))
            self.assertEqual(
                (copy / "b.txt").read_bytes(), (src / "b.txt").read_bytes()
            )

    def test_unpaired_quotes_stay_local(self):
        raw = script(
            r'\setgamedatatitle("Day")',
            r'\text("X")',
            "「Unfinished",
            r"\endtext",
            r'\text("Y")',
            "（Mixed」",
            r"\endtext",
            r'\text("Z")',
            "「Done」　",
            r"\endtext",
        )
        doc, layout = extract(raw, "scene")
        self.assertEqual([r["source"] for r in doc["lines"]], ["Day", "Done"])
        self.assertEqual(
            [b["start"] for b in layout["blocks"] if b.get("warning")], [2, 5]
        )
        doc["lines"][1]["translation"] = "Готово"
        self.assertEqual(
            rebuild(raw, layout, doc), raw.replace(b"Done", "Готово".encode())
        )
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "src"
            src.mkdir()
            (src / "one.txt").write_bytes(raw)
            out = Path(folder) / "out"
            prepare(src, out)
            self.assertIn(
                "one.txt:3", (out / "preview.html").read_text(encoding="utf-8")
            )
        with self.assertRaises(ValueError):
            extract(raw.replace("「Unfinished".encode(), b"unknown"), "scene")
        for closing in ("tail」", "tail）"):
            sample = raw.replace("「Unfinished".encode(), closing.encode())
            doc, layout = extract(sample, "scene")
            self.assertEqual([r["source"] for r in doc["lines"]], ["Day", "Done"])
            self.assertIn("warning", layout["blocks"][0])
            self.assertEqual(rebuild(sample, layout, doc), sample)

    def test_unsafe(self):
        for bad in (
            r'\dlg("A\wait")',
            r'\sel("a",x)',
            r'\sel("","B")',
            r'\dlg("||")',
            r'\unknown("A")',
            r'\setgamedatatitle("A\n")',
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                extract(script(bad), "scene")
        raw = script(r'\dlg("X|Y")')
        doc, layout = extract(raw, "scene")
        for value in ("a|b", 'a"b', r"a\nb", "a\nb"):
            doc["lines"][0]["translation"] = value
            with self.assertRaises(ValueError):
                rebuild(raw, layout, doc)

    def test_legacy_and_inline(self):
        original = script(r'\setgamedatatitle("A\nB")')
        doc, layout = extract(original, "scene")
        self.assertEqual(layout["rules"]["extraction"], 1)
        self.assertEqual(
            [r["id"] for r in doc["lines"]], ["scene/title/1", "scene/title/2"]
        )
        self.assertNotIn("commands", layout)
        raw = script(r'\setgamedatatitle("A")', r"\text", r"Find \V[2]", r"\endtext")
        doc, layout = extract(raw, "scene", inline_codes=True)
        doc["lines"][1]["translation"] = "Найди"
        self.assertEqual(
            rebuild(raw, layout, doc), raw.replace(b"Find", "Найди".encode())
        )
