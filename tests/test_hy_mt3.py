"""Dense Hy-MT3, with no network or model weights."""

import json
import unittest
from unittest.mock import Mock, patch

from dazedtl.compatibility import hy_mt3 as hy
from dazedtl.compatibility import mt_formats
from dazedtl.compatibility.request_parameters import configure_builders
from dazedtl.compatibility.translation import TranslationProvider, request_payload
from dazedtl.settings.preferences import GENERATION_PARAMETERS
from dazedtl.translation.requests import logical_request, sent_text

from tests.test_mt_fixtures import SAMPLES
from tests.test_plamo import completion


def document(**kwargs):
    return hy.document(
        {"u1": "Back", "u2": "Back"},
        model="hy-mt3-7b",
        source="English",
        target="Russian",
        **kwargs,
    )


class DenseTest(unittest.TestCase):
    def test_dense_names(self):
        for model in (
            "tencent/Hy-MT3-1.8B-GGUF",
            "hy-mt3-7b@q8_0",
            "Hy-MT3-7B-Q4_K_M.gguf",
        ):
            self.assertEqual(
                mt_formats.resolve("openai", model),
                {"requestFormat": "hy-mt3-dense-v1"},
            )
        for model in ("hy-mt2-7b", "foo-hy-mt3-7b", "hy-mt3-7b-tuned", "hy-mt3-7b2"):
            self.assertNotIn("requestFormat", mt_formats.resolve("openai", model))
        with self.assertRaisesRegex(ValueError, "30B"):
            mt_formats.resolve("openai", "tencent/Hy-MT3-30B-A3B-GGUF")

    def test_single_user_turn(self):
        body = hy.call(
            document(
                allowance=512, vocab_text="# Game Characters\nMika (Мика)\nRen (Рэн)"
            ),
            "Mika\nBack",
        )
        self.assertEqual([m["role"] for m in body["messages"]], ["user"])
        text = body["messages"][0]["content"]
        self.assertIn("Russian", text)
        self.assertIn("Mika translates to Мика", text)
        self.assertNotIn("Ren", text)
        self.assertTrue(text.endswith("Mika\nBack"))
        self.assertEqual(
            (body["temperature"], body["top_p"], body["max_tokens"]), (0.7, 0.6, 512)
        )
        self.assertFalse(
            {"tools", "response_format", "reasoning_effort", "top_k", "repeat_penalty"}
            & body.keys()
        )

    def test_same_text_distinct_keys(self):
        second = completion("Вернуться")
        second.usage = None
        create = Mock(side_effect=[completion("Назад"), second])
        result = hy.send(document(), create)
        self.assertEqual(json.loads(result["text"]), {"u1": "Назад", "u2": "Вернуться"})
        self.assertEqual(
            (result["prompt_tokens"], result["completion_tokens"]), (10, 3)
        )
        self.assertIn("Назад", create.call_args.kwargs["messages"][0]["content"])

    def test_context_budget(self):
        params = document(
            context=["first", "second", "third"], delivered=["1", "2", "3"]
        )
        text = hy.call(params, "Back")["messages"][0]["content"]
        self.assertNotIn("first", text)
        self.assertIn("second", text)
        self.assertIn("third", text)
        self.assertNotIn("huge", str(hy.call(params, "Back", [["huge" * 9000, "3"]])))
        with self.assertRaisesRegex(ValueError, "8192"):
            hy.call(params, "海" * 9000)

    def test_truncation(self):
        for text, reason in ((" ", "stop"), ("Часть", "length")):
            reply = completion(text)
            reply.choices[0].finish_reason = reason
            create = Mock(return_value=reply)
            with self.assertRaises(ValueError):
                hy.send(document(), create)
            self.assertEqual(create.call_count, 1)

    def test_no_batch_or_clarification(self):
        with self.assertRaisesRegex(ValueError, "request format"):
            request_payload(
                {"context": {}},
                {"requestFormat": hy.POLICY, "protocol": "openai", "mode": "batch"},
            )
        with self.assertRaisesRegex(ValueError, "Russian"):
            hy.document(
                {"x": "hi"}, source="English", target="French", model="translator"
            )

    def test_guided_and_manual_equivalent(self):
        from util import languages, translation

        for code, model in (("ja", "hy-mt3-1.8b"), ("en", "hy-mt3-7b")):
            data = json.loads((SAMPLES / f"{code}-ru.json").read_text(encoding="utf-8"))
            source = data["languages"]["source"]
            lines = {
                f"Line{i}": row["source"] for i, row in enumerate(data["lines"][:3], 1)
            }
            request = logical_request(
                {"id": "pier", "sources": lines},
                {
                    "source_language": source,
                    "target_language": "Russian",
                    "user": "Lines:",
                    "system": "system",
                    "glossary": "",
                    "sfx_reference": "",
                    "preceding_japanese_source_context": [],
                    "request_instructions": "Instructions",
                },
            )
            params = request_payload(
                request,
                {
                    "model": model,
                    "protocol": "openai",
                    "mode": "live",
                    "requestFormat": hy.POLICY,
                },
            )
            provider = object.__new__(TranslationProvider)
            provider.client = Mock()
            create = provider.client.chat.completions.create
            create.return_value = completion("Гавань")
            with (
                languages.reading(source, "Russian"),
                patch.object(translation, "openai", provider.client),
            ):
                configure_builders(
                    translation, GENERATION_PARAMETERS, request_format=hy.POLICY
                )
                mt_formats.configure(translation, hy.POLICY)
                try:
                    user = "\x60\x60\x60json\n" + json.dumps(lines) + "\n\x60\x60\x60"
                    guided = translation.buildOpenAIRequest(
                        "system", user, [], 0, "json", model
                    )
                    self.assertEqual(guided, params)
                    self.assertEqual(
                        translation.requestTokens("system", "", user, [], [])[0],
                        translation.approximate_tokens(sent_text(params)),
                    )
                    create.assert_not_called()
                    reply = translation.sendChatCompletion(guided)
                finally:
                    mt_formats.configure(translation, None)
                    configure_builders(translation, None)
            calls = create.call_args_list[:]
            create.reset_mock()
            self.assertEqual(
                provider.live(params)["text"], reply.choices[0].message.content
            )
            self.assertEqual(create.call_args_list, calls)
            self.assertEqual(len(calls), 3)
            self.assertIn("Гавань", str(calls[2]))
