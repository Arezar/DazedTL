"""Repeatable local runs on synthetic samples, without a network or weights."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import openai
from dazedtl.compatibility import plamo
from dazedtl.translation import translation_file

from tests.test_plamo import completion, template_errors
from tools.local_mt import benchmark
from tools.local_mt.audit import audit


def reply(text, reason="stop", model="active"):
    answer = completion(text)
    answer.model = model
    answer.choices[0].finish_reason = reason
    answer.choices[0].message.reasoning_content = "PRIVATE NOTES"
    return answer


class Series(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "runs"
        self.data = translation_file.read(benchmark.SAMPLES / "ja-ru.json")

    def test_plamo_rejects_truncation_and_uses_only_accepted_pairs(self):
        self.data["lines"] = self.data["lines"][:3]
        create = Mock(
            side_effect=[reply("Гавань"), reply("Часть", "length"), reply("Ключ")]
        )
        rows = list(benchmark.measure(self.data, "translator", create, adapter=plamo))
        self.assertTrue(rows[1]["reason"])
        self.assertIsNone(rows[1]["translation"])
        for call in create.call_args_list:
            self.assertEqual(call.kwargs["model"], "translator")
            self.assertEqual(template_errors(call.kwargs), [])
        messages = create.call_args.kwargs["messages"]
        self.assertIn("target_lang=ru", messages[0]["content"])
        self.assertIn("source_lang=ja", messages[0]["content"])
        self.assertEqual(
            [m["content"] for m in messages if m["role"] == "assistant"], ["Гавань"]
        )

    def invoke(self, create, profile="--plamo"):
        with (
            patch(
                "sys.argv",
                ["benchmark", "translator", "ja", profile, "--series", str(self.out)],
            ),
            patch.object(openai, "OpenAI") as sdk,
        ):
            sdk.return_value.__enter__.return_value.chat.completions.create = create
            sdk.return_value.__enter__.return_value.base_url = (
                "http://127.0.0.1:18087/v1"
            )
            benchmark.main()
            self.assertEqual(
                sdk.call_args.kwargs["base_url"], "http://127.0.0.1:18087/v1"
            )

    def test_three_auditable_runs_exclude_warmup_and_reset_context(self):
        create = Mock(return_value=reply("Гавань"))
        self.invoke(create)
        self.assertEqual(create.call_count, 49)
        for i in [1, 17, 33]:
            self.assertEqual(len(create.call_args_list[i].kwargs["messages"]), 2)
        for i in [1, 2, 3]:
            rows = [
                json.loads(line)
                for line in (self.out / f"run-{i}.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            self.assertEqual(audit(rows)["calls"], 16)
            self.assertNotIn("PRIVATE NOTES", str(rows))
        summary = json.loads((self.out / "series.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["profile"], "plamo3")
        self.assertEqual(len(summary["runs"]), 3)
        self.assertEqual(summary["server_model"], "active")
        with self.assertRaises(SystemExit):
            self.invoke(create)
        self.assertEqual(create.call_count, 49)

    def test_warmup_requires_server_identity(self):
        create = Mock(return_value=reply("Гавань", model=None))
        with self.assertRaises(SystemExit):
            self.invoke(create)
        self.assertEqual(create.call_count, 1)
        self.assertFalse((self.out / "series.json").exists())

    def test_require_complete_choice_before_using_history(self):
        self.data["lines"] = self.data["lines"][:2]
        for bad in [reply("Часть", None), reply("Обрыв")]:
            if bad.choices[0].finish_reason:
                bad.choices[0].message = None
            create = Mock(side_effect=[bad, reply("Ответ")])
            rows = list(benchmark.measure(self.data, "hy-mt3-7b", create))
            self.assertTrue(rows[0]["reason"])
            self.assertIsNone(rows[0]["translation"])
            self.assertNotIn("Часть", str(create.call_args))

    def test_disconnect_or_changed_model_id_stop_series(self):
        for name, failure in [
            (
                "disconnect",
                openai.APIConnectionError(
                    request=httpx.Request("POST", "http://127.0.0.1")
                ),
            ),
            ("changed", reply("Ответ", model="other")),
        ]:
            self.out = self.out.parent / name
            create = Mock(side_effect=[reply("Прогрев"), reply("Первый"), failure])
            with self.assertRaises(SystemExit):
                self.invoke(create)
            self.assertEqual(create.call_count, 3)
            self.assertFalse((self.out / "series.json").exists())
            self.assertEqual(
                len(
                    (self.out / "run-1.jsonl").read_text(encoding="utf-8").splitlines()
                ),
                1,
            )

    def test_general_rejects_reasoning_without_answer(self):
        self.data["lines"] = self.data["lines"][:1]
        answer = reply(None)
        answer.choices[0].message.reasoning_content = '{"1":"Скрытый текст"}'
        rows = list(
            benchmark.general(
                self.data,
                "alias",
                Mock(return_value=answer),
                "http://127.0.0.1:18087/v1",
            )
        )
        self.assertIsNone(rows[0]["translation"])
        self.assertTrue(rows[0]["reason"])
        self.assertNotIn("Скрытый", str(rows))
