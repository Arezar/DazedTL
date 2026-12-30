"""Collect blind judgements and disclose per-model results after review."""

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

LABELS = ("A", "B")
ERRORS = ("meaning", "gender", "term", "technical", "other")


def ballot(review):
    data = json.dumps(review, sort_keys=True, ensure_ascii=False).encode()
    return {
        "review": hashlib.sha256(data).hexdigest(),
        "lines": [{"id": row["id"], "A": None, "B": None} for row in review["lines"]],
    }


def page(review):
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    data = json.dumps([review, ballot(review)], ensure_ascii=False).replace(
        "<", "\\u003c"
    )
    return template.replace("REVIEW_DATA", data)


def score(review, key, marks):
    expected = ballot(review)
    if key.get("review") != expected["review"]:
        raise ValueError("Use the original key for this review.")
    key = key["scenes"]
    rows = review["lines"]
    if (
        not rows
        or marks["review"] != expected["review"]
        or len(marks["lines"]) != len(rows)
        or set(key) != {row["scene"] for row in rows}
    ):
        raise ValueError("Use the complete ballot and original review for this run.")
    names = set(key[rows[0]["scene"]].values())
    if len(names) != 2 or not all(isinstance(n, str) and n for n in names):
        raise ValueError("Expected two model IDs")
    counts = {name: Counter() for name in names}
    for row, line in zip(rows, marks["lines"], strict=True):
        mapping = key[row["scene"]]
        if (
            line["id"] != row["id"]
            or set(mapping) != set(LABELS)
            or set(mapping.values()) != names
        ):
            raise ValueError("The scene key or line order changed.")
        for label, name in mapping.items():
            item = line[label]
            if not isinstance(item, dict):
                raise ValueError(f"{row['id']} {label}: missing judgement")
            seconds = item.get("seconds")
            errors = item.get("errors")
            if (
                type(seconds) not in (int, float)
                or not math.isfinite(seconds)
                or seconds < 0
                or not isinstance(errors, list)
                or any(e not in ERRORS for e in errors)
                or len(errors) != len(set(errors))
                or (not row[label + "_passed"] and "technical" not in errors)
                or (not errors and seconds != 0)
            ):
                raise ValueError(f"{row['id']} {label}: invalid errors or editing time")
            stats = counts[name]
            stats.update(errors)
            stats["accepted"] += int(not errors)
            stats["seconds"] += seconds
    return {
        name: {
            "lines": len(rows),
            "accepted": stats["accepted"],
            "accepted_percent": round(100 * stats["accepted"] / len(rows), 2),
            "minutes_per_100": round(100 * stats["seconds"] / 60 / len(rows), 2),
            "errors": {e: stats[e] for e in ERRORS},
        }
        for name, stats in sorted(counts.items())
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("marks", type=Path)
    args = parser.parse_args()

    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))

    try:
        review = read(args.folder / "review.json")
        result = score(review, read(args.folder / "key.json"), read(args.marks))
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        OSError,
    ) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {"languages": review["languages"], "models": result},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
