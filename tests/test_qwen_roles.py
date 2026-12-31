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

    def test_project_glossary_and_history(self):
        from scenario_txt import library

        path = self.root.parent / "project.json"
        prompts = []

        def request(req):
            messages = json.loads(req.content)["messages"]
            packet = json.loads(messages[1]["content"])
            prompts.append(packet)
            if "терминолог" not in messages[0]["content"]:
                return self.send(req)
            reply = {
                "terms": [
                    {
                        "type": "character",
                        "source": "人",
                        "translation": "Дана"
                        if len(prompts) == 1 and not path.exists()
                        else "Диана",
                        "uncertainty": "low",
                        "gender": "female",
                        "evidence_ids": [3],
                    }
                ],
                "scene": {"summary": "Утро", "evidence_ids": [3]},
            }
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": json.dumps(reply)},
                        }
                    ]
                },
            )

        def chapter(root, folder):
            prompts.clear()
            with httpx.Client(transport=httpx.MockTransport(request)) as client:
                pipeline.run(
                    root,
                    folder,
                    client,
                    qwen_only="qwen",
                    auto=True,
                    memory=library.memory(path, "Japanese", root),
                )
            library.finish(path, "Japanese", root, folder)

        chapter(self.root, self.work)
        other = self.root.parent / "next"
        other.mkdir()
        (other / "scene.txt").write_bytes(SCRIPT)
        chapter(other, self.root.parent / "second")
        self.assertEqual(prompts[0]["previous"]["人"], "Дана")
        self.assertEqual(prompts[0]["previous_scenes"], ["Утро"])
        for packet in prompts[1:]:
            self.assertEqual(packet["context"]["previous_scenes"], ["Утро"])
            self.assertEqual(packet["glossary"][0]["translation"], "Дана")
        data = library.state(path)
        view = library.summary(data, "Japanese")
        self.assertEqual(view["terms"][0]["alternative"], "Диана")
        self.assertEqual(view["terms"][0]["translation"], "Дана")
        self.assertEqual(view["scenes"], 2)
        self.assertEqual(library.summary(data, "English")["terms"], [])
        self.assertEqual(library.memory(path, "Japanese", other)["history"], ["Утро"])

    def test_role_routing(self):
        from scenario_txt.routes import ROLES, resolve

        settings = self.settings_fixture()
        configs = [
            {
                "role": name,
                "connection_id": "",
                "endpoint": f"https://{name}.example/api/v1/",
                "secret": f"token-{name}",
                "model": f"model-{name}",
                "json_mode": True,
            }
            for name in ROLES
        ]
        configs[0].update(connection_id="saved", endpoint="", secret="")
        routes = resolve(settings, configs, 3)
        seen = []

        def respond(request):
            role = request.url.host.split(".")[0]
            seen.append(role)
            self.assertEqual(request.url.path, "/api/v1/chat/completions")
            self.assertEqual(request.headers["Authorization"], "Bearer token-" + role)
            data = json.loads(request.content)
            self.assertEqual(data["model"], "model-" + role)
            self.assertNotIn("chat_template_kwargs", data)
            self.assertNotIn("token-", str(data))
            data["model"] = "qwen"
            return self.send(
                httpx.Request("POST", "http://localhost:47831/", json=data)
            )

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            self.assertEqual(
                pipeline.run(self.root, self.work, client, routes=routes, auto=True),
                "done",
            )
        self.assertEqual(seen, list(ROLES))
        for path in self.work.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"token-", path.read_bytes())

    @staticmethod
    def settings_fixture():
        from types import SimpleNamespace

        from dazedtl.settings.store import Settings

        saved = {
            "id": "saved",
            "protocol": "openai",
            "provider": "custom",
            "endpoint": "https://analyst.example/api/v1",
            "secret": "token-analyst",
            "keyless": False,
        }
        return SimpleNamespace(
            adapter=SimpleNamespace(allow_providers=True),
            _read=lambda: {"revision": 3, "connections": [saved]},
            _connection=Settings._connection,
            _revision=Settings._revision,
            _configured=Settings._configured,
        )

    def test_role_probe_and_redirect(self):
        import threading
        from types import SimpleNamespace
        from unittest.mock import patch

        from scenario_txt.jobs import TxtJobs

        app = SimpleNamespace(
            backend=SimpleNamespace(lock=threading.Lock()),
            translation=SimpleNamespace(settings=self.settings_fixture()),
        )
        jobs = TxtJobs(app)
        config = {
            "role": "editor",
            "model": "example",
            "endpoint": "https://model.example/v1",
            "connection_id": "",
            "secret": "test-only-token",
            "json_mode": False,
        }
        calls = []

        def reply(request):
            data = json.loads(request.content)
            calls.append(data)
            self.assertNotIn("response_format", data)
            self.assertEqual(len(data["messages"]), 1)
            self.assertNotIn("test-only-token", str(data))
            if len(calls) == 1:
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {"content": '{"ok":true}'},
                            }
                        ]
                    },
                )
            return httpx.Response(307, headers={"Location": "https://other.example/"})

        client = httpx.Client
        with patch(
            "scenario_txt.jobs.httpx.Client",
            side_effect=lambda **kw: client(transport=httpx.MockTransport(reply), **kw),
        ):
            self.assertIn("passed", jobs.probe(config, 3)["message"])
            with self.assertRaisesRegex(ValueError, "307"):
                jobs.probe(config, 3)
        self.assertEqual(len(calls), 2)

    def test_role_guards(self):
        from scenario_txt.routes import resolve_one

        settings = self.settings_fixture()
        config = {
            "role": "editor",
            "connection_id": "",
            "endpoint": "http://localhost:47831/v1",
            "model": "model",
            "secret": "",
            "json_mode": False,
        }
        for endpoint in (
            "http://example.org",
            "https://key@host",
            "https://host?key=value",
            "file:///test",
        ):
            with self.assertRaises(ValueError):
                resolve_one(settings, dict(config, endpoint=endpoint), 3)
        with self.assertRaises(ValueError):
            resolve_one(settings, dict(config, connection_id="saved"), 3)
        with self.assertRaises(ValueError):
            resolve_one(settings, dict(config, connection_id="saved", endpoint=""), 2)
        settings.adapter.allow_providers = False
        with self.assertRaises(ValueError):
            resolve_one(settings, config, 3)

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
