import json
import unittest

import httpx

from backend.scenario_txt import glossary
from tests.test_scenario_txt import SCRIPT, extract
from tools.local_mt import context, pipeline, vndb


class Context(unittest.TestCase):
    def test_import(self):
        requests = []

        def respond(r):
            self.assertEqual(str(r.url), "https://api.vndb.org/kana/character")
            args = json.loads(r.content)
            requests.append(args)
            n = args["page"]
            return httpx.Response(
                200,
                json={
                    "more": n == 1,
                    "results": [
                        {
                            "id": "c" + str(n),
                            "name": "A",
                            "original": "人",
                            "sex": ["f", "m"],
                            "vns": [{"id": "v123", "role": "main", "spoiler": 2 - n}],
                        }
                    ],
                },
            )

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            cards = vndb.fetch(client, "https://vndb.org/v123/chars#chars")[
                "characters"
            ]
            with self.assertRaises(ValueError):
                vndb.fetch(client, "https://other.invalid/v123")
        self.assertEqual(len(requests), 2)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["gender"], "female")
        self.assertEqual(vndb.match(cards, ["人"])["人"]["id"], "c2")
        self.assertFalse(vndb.match(cards + [{**cards[0], "id": "c3"}], ["人"]))

    def test_contradictory_gender(self):
        term = {
            "type": "character",
            "source": "人",
            "translation": "Дана",
            "uncertainty": "low",
            "gender": "male",
            "evidence_ids": [3],
        }
        doc = extract(SCRIPT, "scene")[0]
        review = glossary.draft(doc, lambda rows: [term, {**term, "gender": "female"}])
        pipeline._select_terms(doc, review)
        self.assertFalse(review["candidates"][0]["approved"])
        self.assertTrue(glossary.suggestions(doc, review)["terms"][0]["conflict"])

    def test_context_and_evidence(self):
        doc = extract(SCRIPT, "scene")[0]
        cast = {"人": {"gender": "female", "name": "Dana"}}

        def complete(client, port, body):
            data = json.loads(body["messages"][1]["content"])
            self.assertEqual(data["cast"], cast)
            term = {
                "type": "character",
                "source": "人",
                "translation": "Дана",
                "uncertainty": "low",
                "gender": "male",
                "evidence_ids": [3],
            }
            return json.dumps(
                {
                    "terms": [term, {**term, "evidence_ids": [98]}],
                    "scene": {"summary": "Утро", "evidence_ids": [3]},
                }
            )

        review = context.analyze(doc, None, 1, "model", cast, complete)
        self.assertEqual(len(review["rejected"]), 1)
        pipeline._select_terms(doc, review)
        data = context.editor_context(review, "scene", doc["lines"], [])
        self.assertEqual(data["characters"][0]["gender"], "female")
        self.assertEqual(data["summaries"], ["Утро"])
        self.assertFalse(
            context.editor_context(review, "another", doc["lines"], [])["summaries"]
        )

    def test_keep_only_verified_references(self):
        doc = extract(SCRIPT, "scene")[0]

        def complete(*args):
            return json.dumps(
                {
                    "terms": [
                        {
                            "type": "character",
                            "source": "人",
                            "translation": "Дана",
                            "uncertainty": "low",
                            "evidence_ids": [3, 1, 99, 4],
                        }
                    ]
                }
            )

        review = context.analyze(doc, None, 1, "model", {}, complete)
        self.assertEqual(
            review["candidates"][0]["evidence_ids"],
            [r["id"] for r in doc["lines"][2:4]],
        )
        self.assertEqual(review["discarded_references"], 2)

    def test_editor_neighbors_stop_at_scene_boundary(self):
        requests = []

        def respond(request):
            body = json.loads(request.content)
            requests.append(json.loads(body["messages"][1]["content"]))
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": '{"edits":[]}'},
                        }
                    ]
                },
            )

        rows = [
            {
                "id": str(i),
                "source": str(i),
                "translation": "Порт",
                "scene": "one" if i < 17 else "two",
            }
            for i in range(18)
        ]
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            pipeline._propose(
                {"lines": rows},
                client,
                1234,
                "mock",
                {"cast": {"人": {"name": "Dana"}}},
            )
        self.assertEqual(len(requests), 3)
        self.assertEqual(
            [r["source"] for r in requests[0]["context"]["neighbors"]], ["16"]
        )
        self.assertEqual(
            [r["source"] for r in requests[1]["context"]["neighbors"]],
            ["13", "14", "15"],
        )
        self.assertEqual(requests[2]["context"]["neighbors"], [])
        self.assertEqual(requests[1]["context"]["cast"]["人"]["name"], "Dana")

    def test_previous_spelling_is_grounded(self):
        doc = extract(SCRIPT, "scene")[0]
        doc["lines"] = [{**doc["lines"][2], "id": str(i)} for i in range(25)]
        seen = []

        def complete(client, port, body):
            data = json.loads(body["messages"][1]["content"])
            seen.append(data["previous"])
            return json.dumps(
                {
                    "terms": [
                        {
                            "type": "character",
                            "source": "人",
                            "translation": "Дана",
                            "uncertainty": "low",
                            "evidence_ids": [1],
                        }
                    ]
                }
            )

        review = context.analyze(doc, None, 1, "model", {}, complete)
        self.assertEqual(seen, [{}, {"人": "Дана"}])
        self.assertEqual(review["candidates"][0]["evidence_ids"], ["0", "24"])

    def test_russian_editor_role(self):
        def respond(request):
            body = json.loads(request.content)
            self.assertIn("старший редактор", body["messages"][0]["content"])
            self.assertIn("translation", body["messages"][0]["content"])
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": '{"edits":[]}'},
                        }
                    ]
                },
            )

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            pipeline._propose(
                {
                    "lines": [
                        {
                            "id": "a",
                            "source": "港",
                            "translation": "Порт",
                            "scene": "one",
                        }
                    ]
                },
                client,
                1234,
                "mock",
                {},
                profile="vn-ru",
            )

    def test_empty_metadata_keeps_term(self):
        doc = extract(SCRIPT, "scene")[0]

        def complete(*args):
            return json.dumps(
                {
                    "terms": [
                        {
                            "type": "character",
                            "source": "人",
                            "translation": "Дана",
                            "uncertainty": "low",
                            "evidence_ids": [3],
                            "relationships": [],
                            "role": None,
                        }
                    ]
                }
            )

        review = context.analyze(doc, None, 1, "model", {}, complete)
        self.assertEqual(review["candidates"][0]["translation"], "Дана")

    def test_merge_notes(self):
        term = {
            "type": "character",
            "source": "人",
            "translation": "Дана",
            "uncertainty": "low",
            "gender": "unknown",
            "note": "Первая",
            "evidence_ids": [3],
        }
        doc = extract(SCRIPT, "scene")[0]
        review = glossary.draft(
            doc,
            lambda rows: [
                term,
                {**term, "note": "Вторая", "gender": "female", "evidence_ids": [4]},
            ],
        )
        (card,) = review["candidates"]
        self.assertFalse(card["conflict"])
        self.assertEqual(card["gender"], "female")
        self.assertEqual(len(card["evidence_ids"]), 2)
