import unittest

from scenario_txt import names


class DraftNames(unittest.TestCase):
    def setUp(self):
        self.card = {
            "source": "グラス",
            "translation": "Глас",
            "type": "character",
            "gender": "female",
            "approved": True,
        }

    def check(self, source="グラスに", target="К Гласу.", **attrs):
        other = attrs.pop("other", None)
        review = {
            "candidates": [
                {
                    **self.card,
                    "source": attrs.pop("source_key", self.card["source"]),
                    **attrs,
                }
            ]
        }
        if other:
            review["candidates"].append(
                {**self.card, "source": "別", "translation": other}
            )
        row = {"id": "1", "source": source, "translation": target}
        return names.inspect([row], review)

    def test_restore(self):
        for source in ("グラスに", "グラスの"):
            edits, flags = self.check(source)
            self.assertEqual(edits[0]["translation"], "К Глас.")
            self.assertFalse(flags)
        self.assertEqual(
            self.check(
                "Ask Iris.", "Спроси Ириса.", source_key="Iris", translation="Ирис"
            )[0][0]["translation"],
            "Спроси Ирис.",
        )

    def test_no_guessing(self):
        for attrs in [
            {"approved": False},
            {"gender": "male"},
            {"gender": "unknown"},
            {"translation": "Гласа"},
        ]:
            self.assertFalse(self.check(**attrs)[0])
        for source in ["サングラスに", "グラスマンに", "彼女に"]:
            self.assertFalse(self.check(source)[0])
        for target in ["К Глас.", "К Гласу-Миру.", "К Гласову."]:
            self.assertFalse(self.check(target=target)[0])

    def test_possible_plural_is_not_corrected(self):
        edits, flags = self.check(
            "Iris flowers bloomed.",
            "Ирисы расцвели.",
            source_key="Iris",
            translation="Ирис",
        )
        self.assertFalse(edits)
        self.assertIn("1", flags)

    def test_conflicts(self):
        for edits, flags in [
            self.check(conflict=True),
            self.check("グラスとグラス"),
            self.check(target="Глас и Гласа"),
            self.check(target="Вижу Гласа.", other="Гласа"),
        ]:
            self.assertFalse(edits)
            self.assertIn("1", flags)

    def test_project_card_repeated_in_analysis(self):
        row = {"id": "1", "source": "グラスに", "translation": "К Гласу."}
        review = {
            "candidates": [
                {**self.card, "project": True},
                {**self.card, "approved": False},
            ]
        }
        self.assertEqual(len(names.inspect([row], review)[0]), 1)
        review["candidates"][1]["gender"] = "male"
        edits, flags = names.inspect([row], review)
        self.assertFalse(edits)
        self.assertIn("1", flags)

    def test_unapproved_conflict_warns(self):
        edits, flags = self.check(approved=False, conflict=True)
        self.assertFalse(edits)
        self.assertIn("1", flags)

    def test_mixed_forms_remain_for_review(self):
        edit = {
            "source": "グラスに",
            "before": "Глас и Гласа.",
            "translation": "Глас и Глас.",
            "approved": True,
        }
        names.protect([edit], {"candidates": [self.card]})
        self.assertFalse(edit["approved"])

    def test_kanji_followed_by_particle(self):
        edit = {
            "source": "凛に",
            "before": "К Рин.",
            "translation": "К Рину.",
            "approved": True,
        }
        names.protect(
            [edit],
            {"candidates": [{**self.card, "source": "凛", "translation": "Рин"}]},
        )
        self.assertFalse(edit["approved"])

    def test_ambiguous_editor_change(self):
        edit = {
            "source": "グラスに",
            "before": "К Гласу.",
            "translation": "К Глас.",
            "approved": True,
        }
        names.protect([edit], {"candidates": [{**self.card, "conflict": True}]})
        self.assertFalse(edit["approved"])
