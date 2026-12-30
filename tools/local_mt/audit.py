"""Recheck a local benchmark against the bundled sources without sending text."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from dazedtl.translation import translation_file
from dazedtl.translation.results import line_problems, untranslated

from .benchmark import SAMPLES, summary


def sample_for(report):
    if len(report) not in (17, 201):
        raise ValueError("Use a complete benchmark report.")
    info = report[-1]
    size = len(report) - 1
    lang = info.get("language")
    if (
        lang not in ("ja", "en")
        or info.get("lines", info.get("calls")) != size
        or not info.get("requested_model")
    ):
        raise ValueError("Missing benchmark summary.")
    suffix = "-200" if size == 200 else ""
    sample = json.loads(
        (SAMPLES / f"{lang}-ru{suffix}.json").read_text(encoding="utf-8")
    )
    calls = 0
    previous = None
    grouped = "call" in report[0]
    for row, original in zip(report[:-1], sample["lines"], strict=True):
        if any(
            row.get(k) != original.get(k) for k in ("id", "source", "speaker", "scene")
        ):
            raise ValueError(f"Report differs from the sample at {original['id']}.")
        if row.get("reason") in ("APIConnectionError", "APITimeoutError"):
            raise ValueError(
                f"{original['id']}: connection failure invalidates this run."
            )
        answer = row.get("translation")
        if (answer is not None and not isinstance(answer, str)) or (
            not row.get("reason") and not (answer or "").strip()
        ):
            raise ValueError("Expected text or a recorded refusal.")
        if previous is None or not grouped or row["scene"] != previous["scene"]:
            calls += 1
        elif row["seconds"] != previous["seconds"]:
            raise ValueError("Inconsistent scene duration.")
        if ("call" in row) != grouped or (
            grouped and (type(row["call"]) is not int or row["call"] != calls)
        ):
            raise ValueError("Inconsistent scene calls.")
        previous = row
    if info.get("calls") != calls:
        raise ValueError("Inconsistent call count.")
    return sample


def checked_translation(unit, language, text):
    key = unit["id"]
    request = {
        "sources": {key: unit["source"]},
        "constraints": {key: unit["constraints"]},
        "context": {"source_language": language, "target_language": "Russian"},
    }
    problems = line_problems(request, {key: text}, codes=True)
    if problems or untranslated(unit["source"], text, language, "Russian"):
        raise ValueError(f"{key}: {problems.get(key, 'Untranslated')}")
    return text


def audit(report):
    sample = sample_for(report)
    info = report[-1]
    language = sample["languages"]["source"]
    rows = report[:-1]
    failures = Counter()
    refused = []
    servers = set()
    for row, unit in zip(rows, translation_file.units(sample["lines"]), strict=True):
        key = unit["id"]
        seconds = row["seconds"]
        if (
            type(seconds) not in (int, float)
            or not math.isfinite(seconds)
            or seconds <= 0
        ):
            raise ValueError(f"{key}: invalid duration")
        if row.get("server_model"):
            servers.add(row["server_model"])
        if reason := row.get("reason"):
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(f"{key}: invalid refusal")
            failures[reason] += 1
            refused.append(key)
            continue
        text = row["translation"]
        checked_translation(unit, language, text)
    measured = summary(rows)
    if info.get("passed") != measured["passed"]:
        raise ValueError("Accepted count differs from the report.")
    rate = 100 * measured["passed"] / len(rows)
    return {
        "requested_model": info["requested_model"],
        "server_models": sorted(servers),
        "language": info["language"],
        **measured,
        "accepted_percent": rate,
        "meets_98_percent": rate >= 98,
        "failures": dict(failures),
        "refused": refused,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        results = [
            audit(
                [
                    json.loads(line)
                    for line in path.read_text(encoding="utf-8").splitlines()
                ]
            )
            for path in args.reports
        ]
    except (
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
        OSError,
        OverflowError,
    ) as exc:
        parser.error(str(exc))
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
