import json
import tempfile
import unittest
from pathlib import Path

from dazedtl.translation import translation_file as tf

SAMPLES = Path(__file__).parent / "fixtures" / "local_mt"


class Samples(unittest.TestCase):
    def test_sample_contract(self):
        for code, source in (("ja", "Japanese"), ("en", "English")):
            doc = tf.read(SAMPLES / f"{code}-ru.json")
            tf.check_languages(
                doc["languages"], {"source": source, "target": "Russian"}
            )
            rows = tf.units(doc["lines"])
            self.assertEqual((len(rows), len(doc["glossary"])), (16, 3))
            self.assertEqual(rows[11]["source"].count("\\V[3]"), 2)
            with self.assertRaises(ValueError):
                tf.check_languages(
                    doc["languages"], {"source": source, "target": "French"}
                )

    def test_duplicate(self):
        with tempfile.TemporaryDirectory() as folder:
            doc = json.loads((SAMPLES / "ja-ru.json").read_text(encoding="utf-8"))
            doc["lines"].append(doc["lines"][0])
            path = Path(folder) / "duplicate.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(ValueError):
                tf.read(path)

    def test_parallel_benchmark(self):
        from collections import Counter

        layouts = []
        for code in ("ja", "en"):
            doc = tf.read(SAMPLES / f"{code}-ru-200.json")
            small = tf.read(SAMPLES / f"{code}-ru.json")
            self.assertEqual(doc["languages"], small["languages"])
            self.assertEqual(doc["glossary"], small["glossary"])
            self.assertEqual(doc["lines"][:16], small["lines"])
            rows = tf.units(doc["lines"])
            self.assertEqual(len({r["source"] for r in rows}), 200)
            self.assertTrue(all(r["translation"] is None for r in doc["lines"]))
            counts = Counter()
            layout = []
            for row in rows:
                rule = row["constraints"]
                if rule.get("tokens"):
                    counts["codes"] += 1
                elif "\n" in row["source"]:
                    counts["multi"] += 1
                    self.assertEqual(rule["max_lines"], 2)
                elif row["scene"] in ("items", "skills"):
                    counts["database"] += 1
                elif row["kind"] == "ui":
                    counts["ui"] += 1
                else:
                    counts["story"] += 1
                layout.append((row["id"], row["scene"], row["kind"], rule))
            self.assertEqual(
                counts,
                {"story": 80, "ui": 40, "database": 30, "codes": 30, "multi": 20},
            )
            layouts.append(layout)
        self.assertEqual(*layouts)

    def test_benchmark_uses_only_accepted_context_inside_a_scene(self):
        from unittest.mock import Mock

        from tests.test_plamo import completion
        from tools.local_mt.benchmark import measure, summary

        data = tf.read(SAMPLES / "en-ru.json")
        data["lines"] = [data["lines"][i] for i in (3, 4, 5, 8)]
        replies = [
            completion(text)
            for text in (
                "Какой ключ?",
                "Потеряны коды",
                "Раз.\nДва.",
                "Дверь открылась.",
            )
        ]
        for reply in replies:
            reply.choices[0].finish_reason = "stop"
        replies[0].model = "loaded-alias"
        create = Mock(side_effect=replies)
        rows = list(measure(data, "hy-mt3-7b", create))
        self.assertEqual(
            [r["id"] for r in rows], ["pier/04", "pier/05", "pier/06", "vault/09"]
        )
        self.assertEqual(rows[0]["server_model"], "loaded-alias")
        self.assertIsNone(rows[1]["server_model"])
        self.assertTrue(rows[1]["reason"])
        self.assertEqual(summary(rows)["passed"], 3, rows)
        self.assertEqual(create.call_count, 4)
        prompts = [c.kwargs["messages"][0]["content"] for c in create.call_args_list]
        self.assertIn("Какой ключ?", prompts[2])
        self.assertNotIn("Потеряны коды", prompts[2])
        self.assertNotIn("Какой ключ?", prompts[3])
        self.assertIn("Синяя башня", prompts[3])

    def test_blind_review_keeps_scene_context_and_rejects_misaligned_runs(self):
        from tools.local_mt.review import prepare

        sample = tf.read(SAMPLES / "en-ru.json")

        def run(name):
            return [
                {
                    **line,
                    "translation": name + line["id"],
                    "reason": None,
                    "server_model": "private-id",
                    "seconds": 1.2,
                }
                for line in sample["lines"]
            ] + [{"language": "en", "requested_model": name, "calls": 16}]

        a, b = run("one"), run("two")
        review, key = prepare(a, b)
        from tools.local_mt.scoring import ballot, score

        marks = ballot(review)
        for row in marks["lines"]:
            row["A"] = row["B"] = {"errors": [], "seconds": 0}
        _, wrong_key = prepare(a, b)
        with self.assertRaises(ValueError):
            score(review, wrong_key, marks)
        self.assertNotIn("private-id", json.dumps(review))
        for row in review["lines"]:
            self.assertEqual(row["A"], key["scenes"][row["scene"]]["A"] + row["id"])
            self.assertNotIn("seconds", row)
        b[0]["source"] = "different"
        with self.assertRaises(ValueError):
            prepare(a, b)
        with self.assertRaises(ValueError):
            prepare(a, a[:-2] + [a[-1]])

    def test_general_scene_calls_and_rejections(self):
        from unittest.mock import Mock

        from tests.test_plamo import completion
        from tools.local_mt.benchmark import general, summary

        data = tf.read(SAMPLES / "en-ru.json")
        data["lines"] = [data["lines"][i] for i in (0, 1, 8)]
        first = completion('{"1":"Здесь.","2":"Пошли."}')
        first.choices[0].finish_reason = "stop"
        bad = completion('{"1":"Ключ"}')
        bad.choices[0].finish_reason = "length"
        create = Mock(side_effect=[first, bad])
        rows = list(general(data, "custom-alias", create, "http://127.0.0.1:18087/v1"))
        self.assertEqual(summary(rows)["calls"], 2)
        self.assertEqual(summary(rows)["passed"], 2, rows)
        self.assertEqual(rows[1]["translation"], "Пошли.")
        self.assertIsNone(rows[2]["translation"])
        body = create.call_args_list[0].kwargs
        self.assertEqual(body["model"], "custom-alias")
        prompt = json.dumps(body["messages"], ensure_ascii=False)
        for expected in ["Mika", "Синяя башня", data["lines"][0]["source"]]:
            self.assertIn(expected, prompt)
        self.assertNotIn("pier/01", prompt)
        data["lines"] = data["lines"][:2]
        bad.choices[0].finish_reason = "stop"
        rows = list(
            general(
                data,
                "custom-alias",
                Mock(return_value=bad),
                "http://127.0.0.1:18087/v1",
            )
        )
        self.assertTrue(all(row["reason"] for row in rows))

    def test_edit_suggestions_require_approval_and_keep_codes(self):
        from tools.local_mt.edits import apply, propose

        data = tf.read(SAMPLES / "en-ru.json")
        rows = [
            {
                **line,
                "translation": "Я забыл ключ!" if line["id"] == "pier/03" else "Текст",
            }
            for line in data["lines"]
        ]
        report = [
            *rows,
            {"language": "en", "calls": 16, "requested_model": "hy-mt3-7b"},
        ]
        seen = []

        def ask(payload):
            seen.append(payload)
            return (
                [
                    {
                        "id": 3,
                        "translation": "Я забыла ключ!",
                        "reason": "Мика говорит о себе",
                    }
                ]
                if len(seen) == 1
                else []
            )

        invalid = propose(report, lambda _: [])
        with self.assertRaises(ValueError):
            apply(report, invalid)
        for row in rows:
            if row["id"] != "pier/03":
                row["reason"] = "Fixture refusal"
        review = propose(report, ask)
        self.assertEqual(len(seen), 3)
        self.assertEqual(seen[0]["lines"][2]["speaker"], "Mika")
        self.assertEqual(
            apply(report, review)["lines"][2]["translation"], "Я забыл ключ!"
        )
        review["edits"][0]["approved"] = True
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "edited.json"
            path.write_text(json.dumps(apply(report, review)), encoding="utf-8")
            self.assertEqual(tf.read(path)["lines"][2]["translation"], "Я забыла ключ!")
        self.assertEqual(
            apply(report, review)["lines"][2]["translation"], "Я забыла ключ!"
        )
        self.assertEqual(report[2]["translation"], "Я забыл ключ!")
        with self.assertRaises(ValueError):
            propose(
                report,
                lambda _: [
                    {"id": 5, "translation": "Пропали коды", "reason": "Ошибка"}
                ],
            )
        with self.assertRaises(ValueError):
            propose(
                report,
                lambda _: [{"id": 500, "translation": "Текст", "reason": "Ошибка"}],
            )
        report[2]["translation"] = "Другая версия"
        with self.assertRaises(ValueError):
            apply(report, review)

    def test_blind_scores_bind_marks_to_scenes_and_review(self):
        from tools.local_mt.scoring import ballot, page, score

        review = {
            "languages": {"source": "English", "target": "Russian"},
            "glossary": [],
            "lines": [
                {
                    "id": "a/1",
                    "scene": "a",
                    "source": "</script><b>",
                    "A": "Да",
                    "A_passed": True,
                    "B": "Нет",
                    "B_passed": True,
                },
                {
                    "id": "b/1",
                    "scene": "b",
                    "source": "Test",
                    "A": None,
                    "A_passed": False,
                    "B": "Привет",
                    "B_passed": True,
                },
            ],
        }
        key = {
            "a": {"A": "model-one", "B": "model-two"},
            "b": {"B": "model-one", "A": "model-two"},
        }
        marks = ballot(review)
        key = {"review": marks["review"], "scenes": key}
        self.assertNotIn("</script><b>", page(review))
        with self.assertRaises(ValueError):
            score(review, key, marks)
        marks["lines"][0]["A"] = {"errors": [], "seconds": 0}
        marks["lines"][0]["B"] = {"errors": ["meaning", "gender"], "seconds": 30}
        marks["lines"][1]["A"] = {"errors": ["technical"], "seconds": 60}
        marks["lines"][1]["B"] = {"errors": ["term"], "seconds": 12}
        result = score(review, key, marks)
        self.assertEqual(result["model-one"]["accepted_percent"], 50)
        self.assertEqual(result["model-one"]["minutes_per_100"], 10)
        self.assertEqual(result["model-two"]["errors"]["gender"], 1)
        self.assertEqual(result["model-two"]["minutes_per_100"], 75)
        marks["lines"][1]["A"] = {"errors": [], "seconds": 0}
        with self.assertRaises(ValueError):
            score(review, key, marks)
        marks["lines"][1]["A"] = {"errors": ["technical"], "seconds": float("nan")}
        with self.assertRaises(ValueError):
            score(review, key, marks)
        marks["lines"][1]["A"]["seconds"] = 60
        review["lines"][0]["A"] = "Изменено"
        with self.assertRaises(ValueError):
            score(review, key, marks)

    def test_report_audit_rechecks_accepted_translations(self):
        from tools.local_mt.audit import audit

        sample = tf.read(SAMPLES / "en-ru.json")
        report = [
            {
                **row,
                "translation": None,
                "reason": "Rejected",
                "seconds": 0.25,
                "server_model": "alias",
            }
            for row in sample["lines"]
        ]
        report[0].update(translation="Мы пришли.", reason=None)
        report.append(
            {"requested_model": "alias", "language": "en", "calls": 16, "passed": 1}
        )
        result = audit(report)
        self.assertEqual(result["accepted_percent"], 6.25)
        self.assertEqual(result["failures"]["Rejected"], 15)
        self.assertFalse(result["meets_98_percent"])
        report[11].update(translation="Без переменных", reason=None)
        report[-1]["passed"] = 2
        with self.assertRaisesRegex(ValueError, "vault/12"):
            audit(report)
        report[11]["reason"] = "Changed codes"
        report[-1]["passed"] = 1
        report[0]["seconds"] = -1
        with self.assertRaises(ValueError):
            audit(report)

    def test_offline_repairs_keep_rejections_until_validated(self):
        from tools.local_mt.edits import apply, refusals

        sample = tf.read(SAMPLES / "en-ru.json")
        report = [{**row, "reason": "No reply"} for row in sample["lines"]]
        report[0].update(translation="В порту я сойду первой.", reason=None)
        report[13].update(
            translation="Слишком длинный пример для кнопки", reason="Too long"
        )
        report.append({"requested_model": "hy-mt3-1.8b", "language": "en", "calls": 16})
        sheet = refusals(report)
        self.assertEqual(len(sheet["edits"]), 15)
        button = next(row for row in sheet["edits"] if row["id"] == "menu/14")
        self.assertEqual(
            button["constraints"]["max_characters"],
            sample["lines"][13]["max_characters"],
        )
        self.assertIsNone(apply(report, sheet)["lines"][13]["translation"])
        button["approved"] = True
        with self.assertRaisesRegex(ValueError, "menu/14"):
            apply(report, sheet)
        button["translation"] = "Снять"
        output = apply(report, sheet)
        self.assertEqual(output["lines"][13]["translation"], "Снять")
        self.assertEqual(output["lines"][0]["translation"], report[0]["translation"])
        self.assertIsNone(output["lines"][1]["translation"])

    def test_missing_server_cannot_be_scored_as_model_refusals(self):
        from unittest.mock import Mock

        import httpx
        import openai

        from tools.local_mt.audit import sample_for
        from tools.local_mt.benchmark import general, measure

        data = tf.read(SAMPLES / "en-ru.json")
        error = openai.APIConnectionError(
            request=httpx.Request("POST", "http://127.0.0.1:1")
        )
        for stream, extra in ((measure, ()), (general, ("http://127.0.0.1:1/v1",))):
            create = Mock(side_effect=error)
            with self.assertRaisesRegex(ConnectionError, "pier"):
                list(stream(data, "local-alias", create, *extra))
            self.assertEqual(create.call_count, 1)
        report = [{**row, "reason": "APIConnectionError"} for row in data["lines"]]
        report.append({"language": "en", "requested_model": "local-alias", "calls": 16})
        with self.assertRaisesRegex(ValueError, "connection"):
            sample_for(report)
