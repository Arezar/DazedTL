import json
import tempfile
import unittest
from pathlib import Path

import httpx

from tests.test_scenario_txt import SCRIPT
from tools.local_mt import pipeline, qwen


class Roles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "game"
        self.root.mkdir()
        (self.root / "scene.txt").write_bytes(SCRIPT)
        self.work = self.root.parent / "result"
        self.calls = []
        self.evidence = "港"
        self.confidence = "high"
        self.bad_ids = False
        self.fix = "Гавань"

    def send(self, request):
        body = json.loads(request.content)
        self.assertEqual(body["model"], "qwen")
        self.assertEqual(request.url.port, 47831)
        prompt = body["messages"][0]["content"]
        rows = json.loads(body["messages"][1]["content"])["rows"]
        self.calls.append(prompt)
        if getattr(self, "server_error", False):
            self.server_error = False
            return httpx.Response(
                502, json={"error": {"code": "structured_output_failed"}}
            )
        if getattr(self, "limit", False) and "переводчик" in prompt and len(rows) > 2:
            return httpx.Response(
                502, json={"error": {"code": "structured_output_failed"}}
            )
        if "арбитр" in prompt:
            reply = {
                "choices": [
                    {
                        "id": r["id"],
                        "best": getattr(
                            self, "verdict", "A" if r["A"] == self.fix else "B"
                        ),
                        "reason": "Сравнение",
                    }
                    for r in rows
                ]
            }
        elif "терминолог" in prompt:
            reply = {"terms": []}
        elif "переводчик" in prompt:
            reply = {
                "translations": [
                    {"id": r["id"], "translation": "Порт"} for r in reversed(rows)
                ]
            }
            if self.bad_ids:
                reply["translations"][0]["id"] = 1
        elif "старший редактор" in prompt:
            reply = {"edits": []}
        else:
            self.assertIn("смысл", prompt)
            reply = {
                "issues": [
                    {
                        "id": 1,
                        "evidence": self.evidence,
                        "reason": "Точное значение",
                        "translation": self.fix,
                        "confidence": self.confidence,
                        "category": getattr(self, "category", "meaning"),
                    }
                ]
            }
        return httpx.Response(
            200,
            json={
                "model": "qwen",
                "choices": [
                    {"finish_reason": "stop", "message": {"content": json.dumps(reply)}}
                ],
            },
        )

    def start(self):
        with httpx.Client(transport=httpx.MockTransport(self.send)) as c:
            return pipeline.run(self.root, self.work, c, qwen_only="qwen", auto=True)

    def test_four_roles(self):
        self.assertEqual(self.start(), "done")
        self.assertEqual(len(set(self.calls)), 5)
        for name, value in [
            ("translated", "Порт"),
            ("edited", "Порт"),
            ("final", "Гавань"),
        ]:
            self.assertEqual(
                json.loads((self.work / (name + ".json")).read_bytes())["lines"][0][
                    "translation"
                ],
                value,
            )
        self.assertEqual((self.root / "scene.txt").read_bytes(), SCRIPT)

    def test_server_rejects_malformed_json(self):
        self.server_error = True
        self.assertEqual(self.start(), "done")
        self.assertEqual(len(self.calls), 6)

    def test_split_rejected_batch(self):
        self.limit = True
        self.assertEqual(self.start(), "done")
        self.assertEqual(
            len(json.loads((self.work / "translated.json").read_bytes())["lines"]), 5
        )

    def test_final_risks(self):
        risk = qwen.risks
        self.assertIn(
            "Question changed", risk("やめて。気が変わったの。", "Ты передумал?")
        )
        self.assertIn("Speaker changed", risk("I changed my mind.", "Ты передумал."))
        self.assertIn("Stop omitted", risk("Stop. I changed my mind.", "Я передумала."))
        self.assertIn("Negation lost", risk("I don't want it.", "Я хочу этого."))
        self.assertFalse(risk("やめて。気が変わったの。", "Прекрати. Я передумала."))
        self.assertFalse(risk("Don't stop.", "Не останавливайся."))

    def test_spaces(self):
        self.assertTrue(qwen.grounded("A B", "A　B"))
        self.assertFalse(qwen.grounded("AB", "A　B"))

    def test_tie_keeps_original(self):
        self.verdict = "tie"
        self.assertEqual(self.start(), "done")
        self.assertEqual(
            json.loads((self.work / "final.json").read_bytes())["lines"][0][
                "translation"
            ],
            "Порт",
        )

    def test_unverified_name_change(self):
        self.category = "name"
        self.fix = "Дана"
        self.assertEqual(self.start(), "done")
        finding = json.loads((self.work / "semantic.json").read_bytes())["issues"][0]
        self.assertFalse(finding["approved"])
        self.assertFalse(finding["name_supported"])

    def test_mixed_script_edit(self):
        self.fix = "Пoрт"
        self.assertEqual(self.start(), "done")
        self.assertFalse(
            json.loads((self.work / "semantic.json").read_bytes())["issues"][0][
                "approved"
            ]
        )

    def test_missing_evidence(self):
        self.evidence = "other"
        self.assertEqual(self.start(), "done")
        self.assertFalse(
            json.loads((self.work / "semantic.json").read_bytes())["issues"][0][
                "approved"
            ]
        )

    def test_unsafe(self):
        self.fix = '"Порт"'
        self.assertEqual(self.start(), "done")
        self.assertFalse(
            json.loads((self.work / "semantic.json").read_bytes())["issues"][0][
                "approved"
            ]
        )

    def test_uncertain(self):
        self.confidence = "low"
        self.assertEqual(self.start(), "done")
        self.assertFalse(
            json.loads((self.work / "semantic.json").read_bytes())["issues"][0][
                "approved"
            ]
        )

    def test_duplicate(self):
        self.bad_ids = True
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse((self.work / "restored").exists())
        self.bad_ids = False
        self.assertEqual(self.start(), "done")
        self.assertEqual(sum("терминолог" in p for p in self.calls), 1)
