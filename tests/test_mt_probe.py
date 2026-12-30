"""Model aliases and the one-shot local translation check."""

import json
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from dazedtl.compatibility.mt_formats import resolve
from dazedtl.settings import mt_probe, preferences
from dazedtl.settings.execution import Choice, configuration, request_policy
from dazedtl.settings.store import Settings


class ProbeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.adapter = SimpleNamespace(
            allow_providers=True,
            validate_route=lambda _: None,
            settings_metadata=lambda: {
                "values": {
                    "batchsize": 30,
                    "language": "Russian",
                    "model": "fixture-model",
                    "api": "",
                    "API_PROVIDER": "openai",
                }
            },
            model_defaults=SimpleNamespace(
                cached=lambda _: {}, describe=Mock(side_effect=AssertionError)
            ),
        )
        self.adapter.import_settings = lambda: (
            {
                "revision": 0,
                "values": self.adapter.settings_metadata()["values"],
                "engines": {},
            },
            {"keys": {}},
            None,
        )
        self.settings = Settings(temp.name, self.adapter)
        view = self.settings.save_connection(
            self.settings.describe()["revision"], "lmstudio"
        )
        self.identity = view["activeConnectionId"]
        self.settings.save(
            view["revision"],
            self.identity,
            {**view["values"], "model": "translator", "language": "Russian"},
            {
                "translator": {
                    **preferences.DEFAULT_OPTIONS,
                    "translationProfile": "hy-mt3-dense",
                }
            },
        )
        self.settings = Settings(temp.name, self.adapter)
        self.revision = self.settings.describe()["revision"]

    def test_txt_analysis_gate(self):
        gate = mt_probe.txt_server
        args = [self.settings, self.identity, "translator", self.revision, True]
        with self.assertRaisesRegex(ValueError, "General"):
            gate(*args)
        view = self.settings.describe()
        self.settings.save(
            self.revision,
            self.identity,
            view["values"],
            {
                "translator": {
                    **preferences.DEFAULT_OPTIONS,
                    "translationProfile": "general",
                }
            },
        )
        with self.assertRaises(ValueError):
            gate(*args)
        args[3] = self.settings.describe()["revision"]
        self.assertEqual(gate(*args), 1234)
        with self.assertRaises(ValueError):
            gate(self.settings, self.identity, "translator", args[3], False)
        with self.assertRaises(ValueError):
            gate(self.settings, self.identity, "translator", args[3], "false")
        with (
            patch.object(
                mt_probe,
                "destination",
                return_value="https://remote.invalid/v1/chat/completions",
            ),
            self.assertRaises(ValueError),
        ):
            gate(*args)
        self.adapter.allow_providers = False
        with self.assertRaises(ValueError):
            gate(*args)

    def test_alias_roundtrip(self):
        self.assertEqual(
            resolve("openai", "translator", "hy-mt3-dense"),
            {"requestFormat": "hy-mt3-dense-v1"},
        )
        self.assertIn("refusalRetry", resolve("openai", "hy-mt3-7b", "general"))
        with self.assertRaises(ValueError):
            resolve("anthropic", "translator", "hy-mt3-dense")
        with self.assertRaises(ValueError):
            preferences.options(
                {**preferences.DEFAULT_OPTIONS, "translationProfile": "missing"}
            )
        self.assertEqual(
            configuration(self.settings, "live")["requestFormat"], "hy-mt3-dense-v1"
        )
        with self.assertRaisesRegex(ValueError, "Live"):
            request_policy(self.settings, "batch")
        self.assertNotIn(
            "requestFormat",
            request_policy(self.settings, "translate", Choice(self.identity, "other")),
        )
        self.assertIn(
            "refusalRetry",
            request_policy(
                self.settings,
                "translate",
                Choice(self.identity, "translator", {"translationProfile": "general"}),
            ),
        )

    def test_auto_warns_before_launch_and_general_invalidates_estimates(self):
        from dazedtl.settings.execution import batch_reasons
        from dazedtl.translation.repricing import same_requests

        model = "hy-mt3-7b"
        self.adapter.provider_defaults = lambda values: {
            "model": values["model"],
            "batch_supported": True,
            "default_mode": "batch",
        }

        def choose(options):
            view = self.settings.describe()
            self.settings.save(
                view["revision"],
                self.identity,
                {**view["values"], "model": model},
                options,
            )
            return configuration(self.settings, "live")

        auto = choose({})
        reason, unread = batch_reasons(self.settings)
        self.assertIn("Hy-MT3", reason)
        self.assertIn("Live", reason)
        self.assertFalse(unread)
        self.assertEqual(
            self.settings.translation_defaults()["default_mode"], "translate"
        )
        self.adapter.allow_providers = False
        self.assertEqual(
            self.settings.translation_defaults()["default_mode"], "estimate"
        )
        self.adapter.allow_providers = True
        general = choose(
            {model: {**preferences.DEFAULT_OPTIONS, "translationProfile": "general"}}
        )
        self.assertEqual(batch_reasons(self.settings), ("", ""))
        self.assertFalse(same_requests(auto, general))
        self.assertTrue(same_requests(general, configuration(self.settings, "live")))

    def test_alias_is_live_even_on_a_batch_server(self):
        from dazedtl.settings.execution import batch_reasons

        self.adapter.provider_defaults = lambda values: {
            "model": values["model"],
            "batch_supported": True,
            "default_mode": "batch",
        }
        self.assertIn("Hy-MT3", batch_reasons(self.settings)[0])

    def probe(self):
        return mt_probe.run(
            self.settings,
            self.identity,
            "translator",
            "English",
            "Russian",
            self.revision,
        )

    def test_manual_id_without_catalog(self):
        self.assertEqual(self.settings.describe()["connections"][0]["models"], [])
        requests = []

        def answer(request):
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": "Назад"}, "finish_reason": "stop"}
                    ]
                },
            )

        client = httpx.Client
        with patch.object(
            httpx,
            "Client",
            side_effect=lambda **kw: client(
                transport=httpx.MockTransport(answer), **kw
            ),
        ):
            self.assertEqual(self.probe()["translation"], "Назад")
        (request,) = requests
        self.assertNotIn("Authorization", request.headers)
        self.assertEqual(str(request.url), "http://127.0.0.1:1234/v1/chat/completions")
        self.assertEqual(json.loads(request.content)["model"], "translator")

    def test_probe_never_uses_game_or_fallback(self):
        with patch.object(httpx, "Client") as client:
            for address in (
                "https://example.com/v1",
                "http://0.0.0.0/v1",
                "http://localhost.example.com/v1",
            ):
                with (
                    patch.object(mt_probe.providers, "address", return_value=address),
                    self.assertRaises(ValueError),
                ):
                    self.probe()
            self.adapter.allow_providers = False
            with self.assertRaises(ValueError):
                self.probe()
            self.adapter.allow_providers = True
            self.revision += 1
            with self.assertRaises(ValueError):
                self.probe()
            client.assert_not_called()
            self.revision -= 1
            post = client.return_value.__enter__.return_value.post
            post.return_value = httpx.Response(
                302, headers={"Location": "https://example.com/"}
            )
            self.assertEqual(self.probe()["status"], "failed")
            self.assertEqual(post.call_count, 1)
            self.assertFalse(client.call_args.kwargs["follow_redirects"])
            self.assertFalse(client.call_args.kwargs["trust_env"])
