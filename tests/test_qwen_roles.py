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
            if getattr(self, "bad_choice", False):
                reply["choices"][0]["id"] = 99
        elif "терминолог" in prompt:
            reply = {"terms": getattr(self, "terms", [])}
        elif "переводчик" in prompt:
            reply = {
                "translations": [
                    {
                        "id": r["id"],
                        "translation": getattr(self, "raw_title", "Порт")
                        if r["id"] == 1
                        else "Порт",
                    }
                    for r in reversed(rows)
                ]
            }
            if self.bad_ids:
                reply["translations"][0]["id"] = 1
        elif "старший редактор" in prompt:
            if "Проверка стиля" in prompt:
                self.style_input = rows[0]["translation"]
                reply = {"edits": getattr(self, "style_edits", [])}
            else:
                reply = {"edits": getattr(self, "proposals", [])}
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

    def check_guard(self, verdict, expected):
        self.proposals = [{"id": 1, "translation": self.fix, "reason": "Проверка"}]
        if verdict:
            self.verdict = verdict
        self.assertEqual(self.start(), "done")
        edit = json.loads((self.work / "edits.json").read_bytes())["edits"][0]
        self.assertEqual(edit["approved"], expected)
        result = json.loads((self.work / "final.json").read_bytes())
        self.assertEqual(
            result["lines"][0]["translation"], self.fix if expected else "Порт"
        )
        if expected or verdict == "B":
            self.assertEqual([x["candidate"] for x in edit["comparisons"]], ["B", "A"])
        if not expected:
            self.assertTrue(edit["blocked"])

    def test_manual_review_preserves_workspace_version(self):
        from unittest.mock import patch

        from scenario_txt import pipeline as desktop

        with (
            patch.object(desktop, "_digest", wraps=desktop._digest) as digest,
            httpx.Client(transport=httpx.MockTransport(self.send)) as client,
        ):
            self.assertEqual(
                pipeline.run(
                    self.root, self.work, client, qwen_only="qwen", auto=False
                ),
                "glossary",
            )
            self.assertEqual(digest.call_args_list[0].args[0][0][0], 9)

    def test_guard_keeps_draft_on_tie(self):
        self.check_guard("tie", False)

    def test_guard_rejects_position_bias(self):
        self.check_guard("B", False)

    def test_guard_accepts_consistent_choice(self):
        self.check_guard(None, True)

    def test_draft_name_check(self):
        from scenario_txt.pipeline import _apply

        self.raw_title = "У Ириса"
        self.terms = [
            {
                "source": "港",
                "translation": "Ирис",
                "gender": "female",
                "type": "character",
                "uncertainty": "low",
                "evidence_ids": [1],
            }
        ]
        self.assertEqual(self.start(), "done")

        def read(name):
            return json.loads((self.work / (name + ".json")).read_bytes())

        raw = read("translated")
        self.assertEqual(raw["lines"][0]["translation"], self.raw_title)
        self.assertEqual(self.style_input, "У Ирис")
        self.assertEqual(read("final")["lines"][0]["translation"], "У Ирис")
        self.assertTrue(read("names")["edits"][0]["approved"])
        self.assertEqual(_apply(raw, read("edits")), read("edited"))

    def test_guard_indeclinable_names(self):
        from scenario_txt.names import protect as _protect_names

        card = {
            "approved": True,
            "type": "character",
            "gender": "female",
            "source": "ミル",
            "translation": "Мир",
        }

        def check(**overrides):
            edit = {
                "source": "ミル",
                "before": "Зову Мир.",
                "translation": "Зову Мира.",
                "approved": True,
            }
            _protect_names([edit], {"candidates": [{**card, **overrides}]})
            return edit["approved"]

        self.assertFalse(check())
        self.assertTrue(check(approved=False))
        self.assertTrue(check(gender="male"))
        self.assertTrue(check(source="ミルク"))
        self.assertTrue(check(translation="Мира"))

    def test_summary_replays_both_passes(self):
        from scenario_txt.pipeline import _apply, _combined_review

        doc = {"lines": [{"id": "a", "source": "原文", "translation": "Первый"}]}

        def step(before, after):
            return {
                "edits": [
                    {
                        "id": "a",
                        "before": before,
                        "translation": after,
                        "approved": True,
                        "comparisons": [{"best": "A"}],
                    }
                ]
            }

        grammar = step("Первый", "Второй")
        for value in ("Первый", "Третий"):
            style = step("Второй", value)
            final = _apply(_apply(doc, grammar), style)
            summary = _combined_review(grammar, style, final)
            self.assertEqual(_apply(doc, summary), final)
            self.assertNotIn("comparisons", summary["edits"][0])
            self.assertEqual(len(summary["edits"][0]["steps"]), 2)

    def test_bad_arbiter_id_keeps_draft(self):
        self.bad_choice = True
        self.proposals = [{"id": 1, "translation": self.fix, "reason": "Проверка"}]
        self.assertEqual(self.start(), "done")
        edit = json.loads((self.work / "grammar.json").read_bytes())["edits"][0]
        self.assertFalse(edit["approved"])
        self.assertIn("ID", edit["blocked"][0])
        self.assertEqual(
            json.loads((self.work / "final.json").read_bytes())["lines"][0][
                "translation"
            ],
            "Порт",
        )

    def test_separate_reviews(self):
        self.proposals = [{"id": 1, "translation": self.fix, "reason": "Грамматика"}]
        self.style_edits = [
            {"id": 1, "translation": "Красивый порт", "reason": "Стиль"}
        ]
        self.assertEqual(self.start(), "done")
        self.assertEqual(self.style_input, self.fix)
        grammar = json.loads((self.work / "grammar.json").read_bytes())["edits"][0]
        style = json.loads((self.work / "style.json").read_bytes())["edits"][0]
        self.assertTrue(grammar["approved"])
        self.assertFalse(style["approved"])
        self.assertEqual(style["before"], self.fix)
        self.assertEqual(
            json.loads((self.work / "final.json").read_bytes())["lines"][0][
                "translation"
            ],
            self.fix,
        )
        self.assertTrue((self.work / "semantic.json").exists())
        summary = json.loads((self.work / "edits.json").read_bytes())["edits"][0]
        self.assertEqual(summary["steps"], [grammar, style])
        self.assertNotIn("comparisons", summary)
        self.assertEqual(summary["translation"], self.fix)

    def test_period_only_is_not_an_improvement(self):
        self.proposals = [{"id": 1, "translation": "Порт.", "reason": "Точка"}]
        self.fix = "Порт."
        self.assertEqual(self.start(), "done")
        self.assertEqual(
            json.loads((self.work / "final.json").read_bytes())["lines"][0][
                "translation"
            ],
            "Порт",
        )

    def test_four_roles(self):
        self.assertEqual(self.start(), "done")
        self.assertEqual(len(set(self.calls)), 6)
        for name, value in [
            ("translated", "Порт"),
            ("edited", "Порт"),
            ("final", "Порт"),
        ]:
            self.assertEqual(
                json.loads((self.work / (name + ".json")).read_bytes())["lines"][0][
                    "translation"
                ],
                value,
            )
        self.assertEqual((self.root / "scene.txt").read_bytes(), SCRIPT)

        warning = json.loads((self.work / "warnings.json").read_bytes())[0]
        self.assertIn("Гавань", warning["reason"])

    def test_scene_window(self):
        seen = []

        def record(req):
            body = json.loads(req.content)
            data = json.loads(body["messages"][1]["content"])
            seen.append(
                (len(data["full_scene"]), len(data["rows"]), body["max_tokens"])
            )
            return self.send(req)

        with httpx.Client(transport=httpx.MockTransport(record)) as c:
            pipeline.run(
                self.root,
                self.work,
                c,
                qwen_only="qwen",
                auto=True,
                limits={"batch": 2, "output": 1024, "window": 8192},
            )
        self.assertTrue(seen)
        self.assertTrue(
            all(scene == 5 and size <= 2 and cap == 1024 for scene, size, cap in seen),
            seen,
        )

    def test_edit_guard(self):
        for old, new in [
            ("Снег идёт. Он ушёл.", "Он ушёл."),
            ("Он помогает ей.", "Она помогает ему."),
            ("Он пришёл.", "Он ушёл."),
            ("Она ждала его.", "Она ждала её."),
        ]:
            self.assertTrue(qwen.edit_risks(old, new), new)
        self.assertFalse(qwen.edit_risks("Он ждёт.", "Он терпеливо ждёт."))

    def test_trim_scene_and_preserve_rows(self):
        from scenario_txt import generation

        limits = generation.settings({"window": 2048, "batch": 4, "output": 512})
        group = [{"source": "長い台詞" * 60 + str(i)} for i in range(100)]
        rows = [{"id": 1, "source": group[70]["source"]}]
        data = generation.attach({"rows": rows}, group, 70, limits)
        body = generation.body("gemma", "test", data)
        packet = json.loads(body["messages"][1]["content"])
        self.assertEqual(packet["rows"], rows)
        self.assertLess(len(packet.get("full_scene", [])), 100)
        self.assertLessEqual(body["max_tokens"], 512)
        with self.assertRaises(ValueError):
            generation.settings({"batch": 0})
        calls = []

        def smaller(request):
            calls.append(request["max_tokens"])
            if len(calls) == 1:
                httpx.Response(
                    400,
                    text="context window: at most 256 here",
                    request=httpx.Request("POST", "http://localhost"),
                ).raise_for_status()
            return "ok"

        self.assertEqual(generation.bounded(smaller, body), "ok")
        self.assertEqual(calls, [512, 256])

    def test_length_splits_immediately(self):
        requests = []

        def limited(req):
            messages = json.loads(req.content)["messages"]
            if "переводчик" in messages[0]["content"]:
                size = len(json.loads(messages[1]["content"])["rows"])
                requests.append(size)
                if size > 3:
                    return httpx.Response(
                        200, json={"choices": [{"finish_reason": "length"}]}
                    )
            return self.send(req)

        with httpx.Client(transport=httpx.MockTransport(limited)) as client:
            self.assertEqual(
                pipeline.run(self.root, self.work, client, qwen_only="qwen", auto=True),
                "done",
            )
        self.assertEqual(requests, [5, 2, 3])

    def test_check_and_edit_split_reindex(self):
        from scenario_txt import qwen as engine

        data = {"rows": [{"id": i, "source": str(i)} for i in range(1, 6)]}
        for field in ("edits", "issues", "choices", "translations"):

            def send(body, field=field):
                rows = json.loads(body["messages"][1]["content"])["rows"]
                if len(rows) > 2:
                    return "{"
                return json.dumps(
                    {
                        field: [
                            {
                                "id": r["id"],
                                "translation": r["source"],
                                "reason": "проверка",
                                "best": "A",
                                "evidence": "x",
                                "category": "actor",
                                "confidence": "high",
                            }
                            for r in rows
                        ]
                    }
                )

            items = engine._ask(self.root, send, "local", field, data, field)
            self.assertEqual(
                [(k, v["id"], v["translation"]) for k, v in items.items()],
                [(i, i, str(i)) for i in range(1, 6)],
            )

    def test_split_analyst_and_block_loss(self):
        from scenario_txt import context

        def ask(_client, _port, body):
            rows = json.loads(body["messages"][1]["content"])["rows"]
            if len(rows) > 1:
                raise ValueError("Incomplete local response")
            return json.dumps(
                {
                    "terms": [
                        {
                            "type": "term",
                            "source": rows[0]["source"],
                            "translation": "Порт",
                            "uncertainty": "low",
                            "evidence_ids": [1],
                        }
                    ]
                }
            )

        from scenario_txt.codec import extract

        from tests.test_scenario_txt import SCRIPT

        doc, _ = extract(SCRIPT, "scene", inline_codes=True)
        review = context.analyze(doc, None, 8080, "gemma", {}, ask)
        self.assertIn(doc["lines"][0]["id"], review["candidates"][0]["evidence_ids"])

        def simulate(request):
            reply = self.send(request)
            body = json.loads(request.content)
            if "переводчик" in body["messages"][0]["content"]:
                answer = {
                    "translations": [
                        {"id": r["id"], "translation": "Порт. Он пришёл."}
                        for r in json.loads(body["messages"][1]["content"])["rows"]
                    ]
                }
            elif "старший редактор" in body["messages"][0]["content"]:
                answer = {
                    "edits": [{"id": 1, "translation": "Она ушла.", "reason": "Стиль"}]
                }
            else:
                return reply
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": json.dumps(answer)},
                        }
                    ]
                },
            )

        with httpx.Client(transport=httpx.MockTransport(simulate)) as client:
            pipeline.run(self.root, self.work, client, qwen_only="qwen", auto=True)
        self.assertEqual(
            json.loads((self.work / "final.json").read_bytes())["lines"][0][
                "translation"
            ],
            "Порт. Он пришёл.",
        )
        self.assertIn(
            "Возможна потеря предложения",
            json.loads((self.work / "edits.json").read_bytes())["edits"][0]["blocked"],
        )

    def test_server_rejects_malformed_json(self):
        self.server_error = True
        self.assertEqual(self.start(), "done")
        self.assertEqual(len(self.calls), 7)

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
        self.assertEqual(
            seen, ["analyst", "translator", "editor", "editor", "checker", "arbiter"]
        )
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

    def test_reference_scenes(self):
        from scenario_txt.codec import extract

        folder = Path(__file__).parent / "fixtures/scene_quality"
        references = json.loads((folder / "reference.json").read_bytes())
        for path in folder.glob("*/*.txt"):
            doc, _ = extract(
                path.read_bytes(), path.stem, source=path.parent.name, inline_codes=True
            )
            speakers = [r["speaker"] for r in doc["lines"] if r["speaker"]]
            self.assertGreater(len(set(speakers)), 1)
            self.assertEqual(len(speakers), len(references.pop(path.stem)))
        self.assertFalse(references)

    def test_scene_pronouns(self):
        def row(source, translation, scene="gate"):
            return {"scene": scene, "source": source, "translation": translation}

        rows = [
            row("Someone is outside.", "Кто-то снаружи."),
            row("Did they knock?", "Они стучали?"),
            row("Their voice was familiar.", "Голос показался знакомым."),
            row("Ask them.", "Спроси их."),
            row("They came.", "Они пришли.", "next"),
        ]
        label = "Сверьте число местоимения с контекстом"
        self.assertEqual(
            [label in flags for _, flags in qwen.scene_risks(rows)],
            [False, True, False, True, False],
        )
        self.assertFalse(any(label in flags for _, flags in qwen.scene_risks(rows[1:])))
        for last in (rows[-1], row("Talk to them.", "Поговори с ним.")):
            self.assertFalse(
                any(label in flags for _, flags in qwen.scene_risks([rows[0], last]))
            )

    def test_titles_in_dialogue(self):
        label = "Сверьте обращение по титулу"
        self.assertIn(
            label, qwen.risks("Your Highness took it.", "Его Высочество взял это.")
        )
        self.assertIn(
            label, qwen.risks("Your Highness took it.", "Ваше Высочество забрал это.")
        )
        self.assertNotIn(
            label,
            qwen.risks("Your Highness took it.", "Ваше Высочество, вы взяли это."),
        )
        self.assertNotIn(
            label, qwen.risks("His Highness took it.", "Его Высочество взял это.")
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
