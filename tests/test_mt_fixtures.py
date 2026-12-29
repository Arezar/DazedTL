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
