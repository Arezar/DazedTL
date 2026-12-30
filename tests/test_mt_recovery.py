"""Local translation keeps existing validation, receipts and retry rules."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from dazedtl.compatibility import hy_mt3
from dazedtl.compatibility.translation import TranslationProvider
from dazedtl.translation import translation_file, unit_results
from dazedtl.translation.compare import Compare, Game
from dazedtl.translation.jobs import RunStore
from dazedtl.translation.requests import logical_request, result_value
from dazedtl.translation.results import Results, translated
from dazedtl.translation.runner import Runner

from tests.test_mt_fixtures import SAMPLES
from tests.test_plamo import completion
from tests.test_translation import register

PAIR = {"source_language": "English", "target_language": "Russian"}


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        rows = translation_file.units(
            translation_file.read(SAMPLES / "en-ru.json")["lines"]
        )
        self.units = {row["id"]: row for row in rows}

    def request(self, name, *ids):
        return logical_request(
            {
                "id": name,
                "sources": {i: self.units[i]["source"] for i in ids},
                "constraints": {i: self.units[i]["constraints"] for i in ids},
            },
            PAIR,
        )

    def test_repeated_token(self):
        row = self.request("vault", "vault/12")
        valid = {"vault/12": r"Заплатить \V[3]? Точно \V[3]?"}
        self.assertEqual(result_value(row, valid), valid)
        for broken in ({"vault/12": r"Заплатить \V[3]?"}, {"other": "Да"}):
            with self.assertRaises(ValueError):
                result_value(row, broken)

    def test_swapped_color_pair(self):
        from util.runtime_text import restore_script_codes

        row = self.request("pier", "pier/05")
        masks = {"⟦P0⟧": r"\C[2]", "⟦P1⟧": r"\C[0]"}
        for order in ("01", "10"):
            text = restore_script_codes(
                f"Ключ от ⟦P{order[0]}⟧Синей башни⟦P{order[1]}⟧.", masks
            )
            if order == "01":
                self.assertEqual(
                    translated(row, {"pier/05": text}, codes=True)["pier/05"], text
                )
            else:
                with self.assertRaises(ValueError):
                    translated(row, {"pier/05": text}, codes=True)

    def test_compare_profile_change(self):
        compare = Compare(None)
        compare.operations = Mock(return_value=[])

        def candidate(policy):
            row = {"index": 0, "model": "translator", "configuration": policy}
            compare._reuse(
                Game("manual", "p", "owner", "root"), {"candidates": [row]}, {}
            )
            return row

        earlier = candidate({})
        result = {"index": 0, "cost": 0, "lines": [{"translation": "Назад"}]}
        compare.operations.return_value = [
            {"id": "previous", "status": "complete", "result": {"models": [result]}}
        ]
        compare._frozen = Mock(return_value={"candidates": [earlier]})
        self.assertEqual(
            candidate({})["reuse"], {"translation": "previous", "index": 0}
        )
        self.assertNotIn("reuse", candidate({"requestFormat": hy_mt3.POLICY}))

    def store(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        game = Path(folder.name) / "game"
        game.mkdir()
        profile = game.parent / "profile"
        register(profile, "project", game)
        return RunStore(profile), game

    def test_reused_two_line_qa(self):
        store, game = self.store()
        unit = self.units["pier/06"]
        row = self.request("pier", "pier/06")
        with self.assertRaises(ValueError):
            result_value(row, {"pier/06": "Раз.\nДва.\nТри."})
        # A receipt accepted under an older, less restrictive layout.
        unit_results.save_import(
            game,
            {"pier/06": {**unit, "constraints": {}}},
            {"pier/06": "Раз.\nДва.\nТри."},
            "English",
            "Russian",
            "fixture.json",
        )
        listing = Results(game).listing()
        found = unit_results.entries(store, "project", game, listing)
        self.assertTrue(found)
        self.assertEqual(
            unit_results.current(game, [unit], "English", "Russian", found, listing), {}
        )

    def test_reused_export_preserves_protected_punctuation(self):
        store, game = self.store()
        unit = {
            **self.units["pier/06"],
            "source": "Signal —\nSame message",
            "constraints": {"tokens": ["—"], "max_lines": 2},
        }
        text = "Сигнал —\nТо же сообщение"
        unit_results.save_import(
            game,
            {"pier/06": {**unit, "constraints": {}}},
            {"pier/06": text},
            "English",
            "Russian",
            "fixture.json",
        )
        listing = Results(game).listing()
        found = unit_results.entries(store, "project", game, listing)
        answered = unit_results.current(
            game, [unit], "English", "Russian", found, listing
        )
        reused = unit_results.record([unit], answered, found)
        (row,) = Results(game).reused_units(reused, ["pier/06"], listing)
        self.assertEqual(row["translation"], text)

    def test_reused_hand_edit_survives_a_tighter_layout(self):
        store, game = self.store()
        unit = self.units["pier/06"]
        text = "Первый звонок.\nВторой звонок."
        unit_results.save_edit(game, unit, text, "English", "Russian")
        current = {**unit, "constraints": {"max_lines": 1}}
        listing = Results(game).listing()
        found = unit_results.entries(store, "project", game, listing)
        answered = unit_results.current(
            game, [current], "English", "Russian", found, listing
        )
        reused = unit_results.record([current], answered, found)
        (row,) = Results(game).reused_units(reused, ["pier/06"], listing)
        self.assertEqual(row["translation"], text)

    def run_scene(self, interrupt):
        store, game = self.store()
        rows = [
            self.request("first", "pier/01"),
            self.request("second", "pier/02", "pier/03"),
        ]
        for row in rows:
            row["params"] = hy_mt3.document(
                row["sources"], model="translator", source="English", target="Russian"
            )
        plan = {
            "version": 1,
            "kind": "translation",
            "source": str(game),
            "complete": True,
            "requests": rows,
            "configuration": {
                "mode": "live",
                "model": "translator",
                "requestFormat": hy_mt3.POLICY,
            },
            "batch_limits": [50, 100000],
        }
        job = store.create("project", plan, {"cost": 0})
        store.authorize(job)
        edit = unit_results.save_edit(
            game, self.units["pier/06"], "На пристани тихо.", "English", "Russian"
        )
        provider = object.__new__(TranslationProvider)
        provider.client = Mock()
        create = provider.client.chat.completions.create
        create.side_effect = [
            completion("В порту я сойду первым."),
            completion("Хорошо."),
            interrupt,
        ]

        def step():
            Runner(store, job["id"], provider, lambda: None).step()

        if isinstance(interrupt, KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                step()
        else:
            step()
        step()
        saved = store.load(job["id"])[0]
        self.assertEqual(saved["states"]["first"]["state"], "accepted")
        self.assertEqual(saved["states"]["second"]["state"], "uncertain")
        self.assertEqual(create.call_count, 3)
        self.assertIn(edit, Results(game).saved())

    def test_second_call_timeout(self):
        self.run_scene(TimeoutError())

    def test_interrupted_resume(self):
        self.run_scene(KeyboardInterrupt())
