"""Frozen request formats in both provider paths."""

import unittest
from unittest.mock import Mock, patch

from dazedtl.compatibility import mt_formats, plamo
from dazedtl.compatibility.mt_formats import adapter_for, resolve
from dazedtl.compatibility.translation import (
    ProviderFailure,
    TranslationProvider,
    request_payload,
)


class FormatTest(unittest.TestCase):
    def test_preserve_plamo_and_generic(self):
        self.assertEqual(
            resolve("openai", "pfnet/plamo-3-translate-8b"),
            {"requestFormat": "plamo-translate-v1"},
        )
        self.assertIn("refusalRetry", resolve("openai", "my-llm"))
        self.assertIn("refusalRetry", resolve("anthropic", "plamo-3-translate-8b"))
        self.assertIsNone(adapter_for(None))

    def test_unknown_policy_does_not_send(self):
        provider = object.__new__(TranslationProvider)
        provider.client = Mock()
        with self.assertRaises(ValueError):
            adapter_for("removed-v9")
        with self.assertRaises(ProviderFailure):
            provider.live({"format": "removed-v9", "lines": {"id": "Hi"}})
        self.assertFalse(provider.client.mock_calls)

    def test_worker_reset_after_mt(self):
        from util import translation

        with (
            patch.object(translation, "sendChatCompletion") as send,
            patch.object(translation, "requestTokens") as tokens,
        ):
            mt_formats.configure(translation, plamo.POLICY)
            mt_formats.configure(translation, None)
            for hook in (send, tokens):
                hook.remove.assert_called_once_with(hook.layer.call_args.args[0])

    def test_legacy_resume_uses_frozen_payload(self):
        from dazedtl.translation.requests import logical_request

        request = logical_request(
            {"id": "scene", "sources": {"a": "はい"}},
            {
                "user": "Lines:",
                "system": "Translate",
                "glossary": "",
                "sfx_reference": "",
                "preceding_japanese_source_context": [],
                "request_instructions": "",
            },
        )
        config = {
            "endpoint": "http://localhost:1234/v1",
            "model": "translator",
            "protocol": "openai",
            "provider": "lmstudio",
            "mode": "live",
        }
        with patch.object(mt_formats, "resolve", side_effect=AssertionError):
            frozen = request_payload(request, dict(config, requestFormat=plamo.POLICY))
            self.assertEqual(
                frozen,
                plamo.document(
                    {"a": "はい"},
                    model="translator",
                    source="Japanese",
                    target="English",
                ),
            )
            generic = request_payload(
                request, dict(config, model="plamo-3-translate-8b")
            )
            self.assertIn("messages", generic)
            self.assertNotIn("lines", generic)
