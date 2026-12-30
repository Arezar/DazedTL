"""Blind two complete local benchmark runs for side-by-side scene review."""

import argparse
import json
import secrets
from pathlib import Path

from .audit import sample_for
from .scoring import ballot, page


def prepare(first, second):
    sample = sample_for(first)
    if sample_for(second) != sample:
        raise ValueError("Use complete runs on the same language and sample.")
    names = [run[-1]["requested_model"] for run in (first, second)]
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
    review = {
        "run": secrets.token_hex(16),
        "languages": sample["languages"],
        "glossary": sample["glossary"],
        "lines": lines,
    }
    return review, {"review": ballot(review)["review"], "scenes": key}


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
    with (args.output / "review.html").open("x", encoding="utf-8") as html:
        html.write(page(review))
    for filename, document in (("review.json", review), ("key.json", key)):
        with (args.output / filename).open("x", encoding="utf-8") as file:
            json.dump(document, file, ensure_ascii=False, indent=2)
            file.write("\n")


if __name__ == "__main__":
    main()
