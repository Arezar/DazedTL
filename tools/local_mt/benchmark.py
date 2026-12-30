"""Measure single-line Hy-MT3 calls on bundled synthetic scenes only."""

import argparse
import json
import math
import time
from itertools import groupby
from pathlib import Path

import openai
from dazedtl.compatibility import hy_mt3
from dazedtl.translation import translation_file
from dazedtl.translation.results import line_problems, untranslated

SAMPLES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "local_mt"


def measure(data, model, create):
    language = data["languages"]["source"]
    target = data["languages"]["target"]
    vocab = (
        "Here are glossary entries with the approved spelling and translation.\n"
        + "\n".join(
            f"# {term['section']}\n{term['source']} ({term['translation']})"
            for term in data["glossary"]
        )
    )
    units = translation_file.units(data["lines"])
    for scene, group in groupby(units, key=lambda row: row["scene"]):
        history = []
        for unit in group:
            key, source = unit["id"], unit["source"]
            lines = {key: source}
            request = {
                "sources": lines,
                "constraints": {key: unit["constraints"]},
                "context": {"source_language": language, "target_language": target},
            }
            params = hy_mt3.document(
                lines,
                model=model,
                source=language,
                target=target,
                vocab_text=vocab,
                allowance=192,
                context=[pair[0] for pair in history],
                delivered=[pair[1] for pair in history],
            )
            server_model = None

            def recorded(**kwargs):
                nonlocal server_model
                response = create(**kwargs)
                server_model = getattr(response, "model", None)
                return response

            started = time.monotonic()
            text = None
            try:
                result = hy_mt3.send(params, recorded)
            except openai.APIError as error:
                reason = type(error).__name__
            except ValueError as error:
                reason = str(error)
            else:
                text = json.loads(result["text"])[key]
                reason = line_problems(request, {key: text}, codes=True).get(key)
                if untranslated(source, text, language, target):
                    reason = "Untranslated"
                if not reason:
                    history = [*history[-1:], (source, text)]
            yield {
                "id": key,
                "server_model": server_model,
                "scene": scene,
                "source": source,
                "speaker": unit["speaker"],
                "translation": text,
                "reason": reason,
                "seconds": time.monotonic() - started,
            }


def summary(rows):
    times = sorted(row["seconds"] for row in rows)
    passed = sum(not row["reason"] for row in rows)
    return {
        "calls": len(rows),
        "passed": passed,
        "p95_seconds": round(times[math.ceil(len(times) * 0.95) - 1], 3),
        "passed_per_minute": round(60 * passed / sum(times), 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=["hy-mt3-1.8b", "hy-mt3-7b"])
    parser.add_argument("language", choices=["ja", "en"])
    parser.add_argument("--port", type=int, default=18087)
    parser.add_argument("--full", action="store_true", help="200 lines instead of 16")
    args = parser.parse_args()
    suffix = "-200" if args.full else ""
    data = translation_file.read(SAMPLES / f"{args.language}-ru{suffix}.json")
    rows = []
    with openai.OpenAI(
        base_url=f"http://127.0.0.1:{args.port}/v1",
        api_key="not-needed",
        organization="",
        project="",
        max_retries=0,
        timeout=90,
        http_client=openai.DefaultHttpxClient(trust_env=False, follow_redirects=False),
    ) as client:
        for row in measure(data, args.model, client.chat.completions.create):
            print(json.dumps(row, ensure_ascii=False), flush=True)
            rows.append(row)
    print(
        json.dumps(
            {"requested_model": args.model, "language": args.language, **summary(rows)}
        )
    )


if __name__ == "__main__":
    main()
