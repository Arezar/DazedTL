"""Blind two complete local benchmark runs for side-by-side scene review."""

import argparse
import json
import secrets
from pathlib import Path

from .benchmark import SAMPLES


def prepare(first, second):
    if not first or not second:
        raise ValueError("Expected two complete benchmark reports.")
    info = first[-1]
    language, size = info.get("language"), info.get("lines", info.get("calls"))
    if language not in ("ja", "en") or size not in (16, 200):
        raise ValueError("Missing benchmark summary.")
    suffix = "-200" if size == 200 else ""
    path = SAMPLES / f"{language}-ru{suffix}.json"
    sample = json.loads(path.read_text(encoding="utf-8"))
    names = []
    for run in (first, second):
        summary = run[-1]
        if (
            len(run) != size + 1
            or summary.get("language") != language
            or summary.get("lines", summary.get("calls")) != size
            or not summary.get("requested_model")
        ):
            raise ValueError("Use complete runs on the same language and sample.")
        if summary.get("calls") != len(
            {r.get("call", i) for i, r in enumerate(run[:-1])}
        ):
            raise ValueError("Inconsistent call count.")
        names.append(summary["requested_model"])
        for row, original in zip(run[:-1], sample["lines"], strict=True):
            if any(
                row.get(k) != original.get(k)
                for k in ("id", "scene", "source", "speaker")
            ):
                raise ValueError(f"Report differs from the sample at {original['id']}.")
            if not row.get("reason") and not row.get("translation"):
                raise ValueError("A missing translation needs a refusal reason.")
    if names[0] == names[1]:
        raise ValueError("Choose two distinct models.")
    key = {}
    lines = []
    for original, a, b in zip(sample["lines"], first[:-1], second[:-1], strict=True):
        scene = original["scene"]
        if scene not in key:
            order = names if secrets.randbelow(2) else names[::-1]
            key[scene] = dict(zip(("A", "B"), order, strict=True))
        line = {k: v for k, v in original.items() if k != "translation"}
        answers = dict(zip(names, (a, b), strict=True))
        for label, name in key[scene].items():
            answer = answers[name]
            line[label] = answer["translation"]
            line[f"{label}_passed"] = not answer["reason"]
        lines.append(line)
    return {
        "languages": sample["languages"],
        "glossary": sample["glossary"],
        "lines": lines,
    }, key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs=2)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    review, key = prepare(
        *[
            [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            for path in args.reports
        ]
    )
    args.output.mkdir(mode=0o700)
    for filename, document in (("review.json", review), ("key.json", key)):
        with (args.output / filename).open("x", encoding="utf-8") as file:
            json.dump(document, file, ensure_ascii=False, indent=2)
            file.write("\n")


if __name__ == "__main__":
    main()
