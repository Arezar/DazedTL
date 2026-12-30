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

    def test_pixel_wrap(self):
        from backend.scenario_txt.wrapping import Window

        window = Window(len, 8, 2, {})
        self.rows[2]["translation"] = "Вот наш дом"
        copy = rebuild(SCRIPT, self.layout, self.doc, window=window)
        self.assertIn("「Вот наш\r\n　дом」", copy.decode("utf-8-sig"))
        for bad in ["оченьдлинно", "Раз два три четыре", "Уже\nдве\nтри"]:
            self.rows[2]["translation"] = bad
            with self.assertRaisesRegex(ValueError, "block/0001"):
                rebuild(SCRIPT, self.layout, self.doc, window=window)
        with self.assertRaisesRegex(ValueError, "N"):
            window.wrap(r"Я \N[1]", self.layout["blocks"][0])
        window = Window(len, 8, 3, {r"\N[1]": "Мария"})
        self.assertEqual(
            window.wrap(r"Это \C[1]\N[1]\C[0]", self.layout["blocks"][0]),
            "Это\n" + r"\C[1]\N[1]\C[0]",
        )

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

    def test_inline_fragments(self):
        raw = SCRIPT.replace(
            "朝だ。".encode(), rb"Pay \V[3] to \C[2]Ren\C[0] or \V[3] to \N[1]."
        )
        with self.assertRaises(ValueError):
            extract(raw, "pier", source="English")
        doc, layout = extract(raw, "pier", source="English", inline_codes=True)
        self.assertEqual(rebuild(raw, layout, doc), raw)
        parts = doc["lines"][4:]
        self.assertEqual(
            [row["source"] for row in parts], ["Pay", "to", "Ren", "or", "to"]
        )
        parts[0]["translation"] = "Заплати"
        with self.assertRaisesRegex(ValueError, "partial"):
            rebuild(raw, layout, doc)
        for row, text in zip(
            parts, ["Заплати", "для", "Рэна", "или", "для"], strict=True
        ):
            row["translation"] = text
        self.assertIn(
            r"Заплати \V[3] для \C[2]Рэна\C[0] или \V[3] для \N[1].",
            rebuild(raw, layout, doc).decode("utf-8-sig"),
        )
        parts[0]["translation"] = "Раз\nДва\nТри"
        parts[1]["translation"] = "И\nещё"
        with self.assertRaisesRegex(ValueError, "line count"):
            rebuild(raw, layout, doc)

    def test_inline_rejects_unsafe_codes(self):
        for body in (
            rb"\wait",
            rb"\V[x]",
            rb"\C[0]abc",
            rb"\C[2]abc",
            rb"\C[1]\C[2]abc\C[0]\C[0]",
            rb"\V[1]\other",
        ):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "pier:4"):
                extract(SCRIPT.replace("風".encode(), body), "pier", inline_codes=True)

    def test_inline_bad_color_reports_physical_line(self):
        for code in (rb"\C[2]", rb"\C[0]"):
            with self.assertRaisesRegex(ValueError, "pier:5"):
                extract(
                    SCRIPT.replace("吹く".encode(), code), "pier", inline_codes=True
                )


class Collection(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.root = self.base / "source"
        self.root.mkdir()
        self.prepared = self.base / "prepared"
        self.copy = self.base / "copy"
        for scene in ("a", "b"):
            (self.root / scene).mkdir()
            (self.root / scene / "夜.TXT").write_bytes(SCRIPT)
        (self.root / "broken.txt").write_bytes(SCRIPT.replace("風".encode(), rb"\wait"))

    def test_preview_and_roundtrip(self):
        from tools.scenario_txt.collection import prepare, restore

        path = self.root / "a/夜.TXT"
        path.write_bytes(
            SCRIPT.replace("朝だ。".encode(), r"<script>朝だ。\N[1]".encode())
        )
        report = prepare(self.root, self.prepared, inline_codes=True)
        self.assertEqual(report, {"files": 3, "scenes": 2, "lines": 10, "skipped": 1})
        preview = (self.prepared / "preview.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", preview)
        self.assertIn("&lt;script&gt;", preview)
        self.assertIn("broken.txt:4", preview)
        doc = translation_file.read(self.prepared / "manual.json")
        rows = doc["lines"]
        self.assertEqual(len({row["id"] for row in rows}), 10)
        self.assertNotIn("夜.TXT", str(rows))
        self.assertNotIn("\\", str([r["source"] for r in rows]))
        layout = json.loads((self.prepared / "layout.json").read_text(encoding="utf-8"))
        result = translation_file.document(doc["languages"], rows)
        result["lines"][0]["translation"] = "Гавань"
        restore(self.root, layout, result, self.copy)
        for src in self.root.rglob("*"):
            if src.is_file():
                expected = src.read_bytes()
                if src == path:
                    expected = expected.replace("港".encode(), "Гавань".encode())
                self.assertEqual(
                    (self.copy / src.relative_to(self.root)).read_bytes(), expected
                )
        (self.root / "0.txt").write_bytes(SCRIPT)
        other = self.base / "again"
        prepare(self.root, other, inline_codes=True)
        self.assertEqual(
            translation_file.read(other / "manual.json")["lines"][5]["id"],
            rows[0]["id"],
        )

    def test_refuse_stale_and_unsafe_paths(self):
        from tools.scenario_txt.collection import prepare, restore

        with self.assertRaises(ValueError):
            prepare(self.root, self.root / "output")
        prepare(self.root, self.prepared)
        layout = json.loads((self.prepared / "layout.json").read_text(encoding="utf-8"))
        result = json.loads((self.prepared / "manual.json").read_text(encoding="utf-8"))
        result["lines"].pop()
        with self.assertRaises(ValueError):
            restore(self.root, layout, result, self.copy)
        self.assertFalse(self.copy.exists())
        result = json.loads((self.prepared / "manual.json").read_text(encoding="utf-8"))
        (self.root / "broken.txt").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            restore(self.root, layout, result, self.copy)
        self.assertFalse(self.copy.exists())


class Glossary(unittest.TestCase):
    def setUp(self):
        self.doc, _ = extract(SCRIPT, "private_scene")
        self.term = {
            "type": "character",
            "source": "人",
            "translation": "Человек",
            "evidence_ids": [3],
            "uncertainty": "unknown",
            "note": "Говорящий",
        }

    def test_local_draft_deduplicates_and_requires_approval(self):
        from tools.scenario_txt.glossary import approved, draft

        other = {**self.term, "translation": "Персонаж"}

        def answer(rows):
            self.assertNotIn("private_scene", str(rows))
            self.assertNotIn("translation", str(rows))
            return [self.term, {**self.term, "evidence_ids": [4]}, other]

        review = draft(self.doc, answer)
        a, b = review["candidates"]
        self.assertEqual(a["evidence_ids"], [r["id"] for r in self.doc["lines"][2:4]])
        self.assertTrue(a["conflict"] and b["conflict"])
        self.assertEqual(approved(self.doc, review)["glossary"], [])
        a["approved"] = b["approved"] = True
        with self.assertRaises(ValueError):
            approved(self.doc, review)
        b["approved"] = False
        value = approved(self.doc, review)
        self.assertEqual(value["glossary"][0]["translation"], "Человек")
        self.assertNotIn("glossary", self.doc)
        self.doc["lines"][0]["source"] = "other"
        with self.assertRaises(ValueError):
            approved(self.doc, review)

    def test_invented_evidence_is_rejected(self):
        from tools.scenario_txt.glossary import draft

        for change in (
            {"source": "ミカ"},
            {"evidence_ids": [1]},
            {"evidence_ids": [99]},
            {"translation": "x\ny"},
            {"evidence_ids": []},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                draft(self.doc, lambda rows, change=change: [{**self.term, **change}])

    def test_approved_speaker_and_transport(self):
        import httpx

        from tools.scenario_txt.glossary import approved, draft, request

        seen = []

        def answer(req):
            seen.append(req)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": json.dumps([self.term])},
                        }
                    ]
                },
            )

        with httpx.Client(transport=httpx.MockTransport(answer)) as client:
            review = draft(
                self.doc, lambda rows: request(client, 1234, "translator", rows)
            )
        (call,) = seen
        self.assertEqual(str(call.url), "http://127.0.0.1:1234/v1/chat/completions")
        self.assertNotIn("Authorization", call.headers)
        data = json.loads(call.content)
        self.assertNotIn("private_scene", str(data))
        self.assertNotIn("endtext", str(data))
        item = review["candidates"][0]
        self.assertEqual(item["examples"][0]["source"], "風が吹く")
        item["approved"] = True
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ready.json"
            path.write_text(json.dumps(approved(self.doc, review)), encoding="utf-8")
            self.assertEqual(
                translation_file.read(path)["glossary"][0]["section"], "Game Characters"
            )

    def test_validate_before_sending_and_saving(self):
        from unittest.mock import Mock

        from tools.scenario_txt.glossary import approved, draft

        ask = Mock(return_value=[])
        for doc in (
            {**self.doc, "glossary": [self.term]},
            {**self.doc, "lines": self.doc["lines"] * 2},
        ):
            with self.assertRaises(ValueError):
                draft(doc, ask)
        ask.assert_not_called()
        for source in ("#Ren", "Ren / Len", "Ren／Len", "Guard (East)"):
            self.doc["lines"][2]["speaker"] = source
            review = draft(
                self.doc, lambda rows, source=source: [{**self.term, "source": source}]
            )
            review["candidates"][0]["approved"] = True
            with self.assertRaises(ValueError):
                approved(self.doc, review)

    def test_cards_scene_and_unsupported_claims(self):
        from tools.scenario_txt.glossary import approved, draft

        card = {
            **self.term,
            "role": "капитан",
            "gender": "female",
            "address": "на вы",
            "relationships": "наставница",
        }
        scene = {"summary": "Сцена у моря", "evidence_ids": [3, 5]}
        review = draft(self.doc, lambda rows: {"terms": [card], "scene": scene})
        entry = review["candidates"][0]
        self.assertEqual(entry["gender"], "female")
        self.assertEqual(
            review["scenes"][0]["evidence_ids"],
            [self.doc["lines"][n]["id"] for n in [2, 4]],
        )
        self.assertIsNone(review["scenes"][0]["examples"][1]["speaker"])
        entry["approved"] = True
        note = approved(self.doc, review)["glossary"][0]["note"]
        for value in ("капитан", "женский", "на вы", "наставница"):
            self.assertIn(value, note)
        with self.assertRaises(ValueError):
            draft(
                self.doc,
                lambda rows: {"terms": [], "scene": {**scene, "evidence_ids": [99]}},
            )
        with self.assertRaises(ValueError):
            draft(self.doc, lambda rows: [{**card, "gender": "guessed"}])
        uncertain = draft(self.doc, lambda rows: [self.term])["candidates"][0]
        self.assertEqual(uncertain["gender"], "unknown")
        self.assertEqual(uncertain["role"], "")
