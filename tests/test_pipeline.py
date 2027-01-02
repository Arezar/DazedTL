import json
import tempfile
import unittest
from pathlib import Path

import httpx

from tests.test_scenario_txt import SCRIPT
from tools.local_mt.pipeline import run


class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "game"
        self.root.mkdir()
        (self.root / "scene.txt").write_bytes(SCRIPT)
        self.work = self.root.parent / "work"
        self.calls = []
        self.fail = True
        self.edit_id = 1
        self.client = httpx.Client(transport=httpx.MockTransport(self.respond))
        self.addCleanup(self.client.close)

    def respond(self, request):
        self.assertEqual(request.url.host, "127.0.0.1")
        body = json.loads(request.content)
        model = body["model"]
        self.calls.append(model)
        if model == "analyst":
            text = json.dumps(
                {
                    "terms": [
                        {
                            "type": "location",
                            "source": "港",
                            "translation": "Гавань",
                            "uncertainty": getattr(self, "risk", "low"),
                            "evidence_ids": [1],
                        }
                    ]
                }
            )
        elif model == "checker":
            if "арбитр" in body["messages"][0]["content"]:
                text = json.dumps(
                    {"choices": [{"id": 1, "best": "tie", "reason": "Равнозначно"}]}
                )
            else:
                text = json.dumps({"issues": []})
        elif model == "editor":
            text = json.dumps(
                {
                    "edits": [
                        {
                            "id": self.edit_id,
                            "translation": getattr(self, "proposal", "Гавань"),
                            "reason": "Термин",
                        }
                    ]
                }
            )
        else:
            if self.fail and self.calls.count(model) == 2:
                raise httpx.ReadTimeout("offline")
            text = getattr(self, "mt", "Порт")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": text, "reasoning_content": "hidden"},
                    }
                ]
            },
        )

    def start(self):
        return run(
            self.root, self.work, self.client, analyst="analyst", editor="editor"
        )

    def approve(self, name, field):
        p = self.work / name
        data = json.loads(p.read_bytes())
        data[field][0]["approved"] = True
        data["reviewed"] = True
        p.write_text(json.dumps(data), encoding="utf8")

    def test_hybrid_guard_uses_checker_when_available(self):
        self.fail = False
        self.assertEqual(
            run(
                self.root,
                self.work,
                self.client,
                editor="editor",
                checker="checker",
                auto=True,
            ),
            "done",
        )
        self.assertEqual(self.calls.count("checker"), 2)
        final = json.loads((self.work / "final.json").read_bytes())
        self.assertEqual(final["lines"][0]["translation"], "Порт")

    def test_resume_and_approve(self):
        self.assertEqual(self.start(), "glossary")
        self.assertEqual(self.start(), "glossary")
        self.assertEqual(self.calls, ["analyst"])
        self.approve("glossary.json", "candidates")
        with self.assertRaises(httpx.ReadTimeout):
            self.start()
        self.assertEqual(self.start(), "edits")
        self.assertFalse((self.work / "restored").exists())
        self.approve("edits.json", "edits")
        self.assertEqual(self.start(), "done")
        self.assertEqual(self.calls, ["analyst"] + ["hy-mt3-7b"] * 6 + ["editor"])
        self.assertEqual((self.root / "scene.txt").read_bytes(), SCRIPT)
        result = (self.work / "restored" / "scene.txt").read_text(encoding="utf-8-sig")
        self.assertIn(r'\setgamedatatitle("Гавань\nПорт")', result)
        self.assertNotIn("hidden", result)

    def test_auto(self):
        self.fail = False
        for rejected in (False, True):
            work = self.work.with_name(str(rejected))
            if rejected:
                self.risk = "high"
                self.proposal = '"Гавань"'
            self.assertEqual(
                run(
                    self.root,
                    work,
                    self.client,
                    analyst="analyst",
                    editor="editor",
                    auto=True,
                ),
                "done",
            )
            final = json.loads((work / "final.json").read_bytes())
            self.assertEqual(bool(final["glossary"]), not rejected)
            self.assertEqual(
                final["lines"][0]["translation"], "Порт" if rejected else "Гавань"
            )
            self.assertEqual(
                json.loads((work / "edits.json").read_bytes())["edits"][0]["approved"],
                not rejected,
            )

    def test_fast_and_invalid_translation(self):
        self.fail = False
        self.mt = "日本語"
        self.assertEqual(run(self.root, self.work, self.client), "edits")
        self.assertFalse((self.work / "restored").exists())
        self.approve("edits.json", "edits")
        with self.assertRaises(ValueError):
            run(self.root, self.work, self.client)
        self.assertFalse((self.work / "restored").exists())
        self.mt = "Порт"
        self.assertEqual(
            run(self.root, self.root.parent / "second", self.client), "done"
        )

    def test_unsafe_titles_are_repairable(self):
        self.fail = False
        self.mt = '"Порт"'
        self.assertEqual(run(self.root, self.work, self.client), "edits")
        p = self.work / "edits.json"
        data = json.loads(p.read_bytes())
        self.assertEqual(len(data["issues"]), 2)
        for edit in data["edits"]:
            edit.update(approved=True, translation="Порт")
        data["reviewed"] = True
        p.write_text(json.dumps(data), encoding="utf8")
        self.assertEqual(run(self.root, self.work, self.client), "done")
        self.assertEqual(len(self.calls), 5)

    def test_wrong_id_and_source_change(self):
        self.start()
        self.approve("glossary.json", "candidates")
        self.fail = False
        self.edit_id = 999
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse((self.work / "edits.json").exists())
        (self.root / "scene.txt").write_bytes(SCRIPT + b"\r\n")
        with self.assertRaises(ValueError):
            self.start()
        self.assertEqual(self.calls.count("editor"), 1)
