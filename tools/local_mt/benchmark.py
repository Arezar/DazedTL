"""Measure Hy-MT3 lines or General chat scenes on bundled synthetic scenes only."""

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


def glossary(data):
    return (
        "Here are glossary entries with the approved spelling and translation.\n"
        + "\n".join(
            f"# {term['section']}\n{term['source']} ({term['translation']})"
            for term in data["glossary"]
        )
    )


def _api_failure(location, error):
    if isinstance(error, openai.APIConnectionError):
        raise ConnectionError(
            f"{location}: server connection lost or timed out. Run incomplete."
        ) from error
    return type(error).__name__


def measure(data, model, create):
    language = data["languages"]["source"]
    target = data["languages"]["target"]
    vocab = glossary(data)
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
                reason = _api_failure(key, error)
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


def general(data, model, create, endpoint):
    """Use Manual's General request builder and numbered line keys per scene."""
    from dazedtl.compatibility.translation import request_payload
    from dazedtl.translation import requests

    language = data["languages"]["source"]
    target = data["languages"]["target"]
    config = {
        "model": model,
        "protocol": "openai",
        "provider": "custom",
        "endpoint": endpoint,
        "lineKeys": requests.LINE_KEYS,
        "mode": "live",
        "maxOutputTokens": 4096,
    }
    units = translation_file.units(data["lines"])
    for call, (scene, group) in enumerate(
        groupby(units, key=lambda row: row["scene"]), 1
    ):
        batch = list(group)

        def field(name, batch=batch):
            return {unit["id"]: unit[name] for unit in batch}

        logical = requests.logical_request(
            {
                "id": scene,
                "sources": field("source"),
                "speakers": field("speaker"),
                "kinds": field("kind"),
                "constraints": field("constraints"),
            },
            {
                "source_language": language,
                "target_language": target,
                "user": "",
                "system": f"Translate {language} game dialogue, narration and interface text into natural {target}. Preserve meaning, voice and protected codes. Use the approved glossary.",
                "request_instructions": "",
                "preceding_japanese_source_context": [],
                "glossary": glossary(data),
                "sfx_reference": "",
            },
        )
        params = request_payload(logical, config)
        started = time.monotonic()
        error = None
        answers = {}
        server_model = None
        issues = {}
        try:
            response = create(**params)
            server_model = getattr(response, "model", None)
            if not response.choices or response.choices[0].finish_reason != "stop":
                raise ValueError("Incomplete scene response")
            content = response.choices[0].message.content
            answers = requests.result_value(
                logical, requests.from_provider(logical, config, content)
            )
            issues = line_problems(logical, answers, codes=True)
        except openai.APIError as exc:
            error = _api_failure(scene, exc)
        except ValueError as exc:
            error = str(exc)
        elapsed = time.monotonic() - started
        for unit in batch:
            key = unit["id"]
            text = answers.get(key)
            reason = error or issues.get(key)
            if text and untranslated(unit["source"], text, language, target):
                reason = "Untranslated"
            yield {
                "id": key,
                "server_model": server_model,
                "scene": scene,
                "source": unit["source"],
                "speaker": unit["speaker"],
                "translation": text,
                "reason": reason,
                "call": call,
                "seconds": elapsed,
            }


def summary(rows):
    times = sorted(
        {row.get("call", i): row["seconds"] for i, row in enumerate(rows)}.values()
    )
    passed = sum(not row["reason"] for row in rows)
    return {
        "calls": len(times),
        "lines": len(rows),
        "passed": passed,
        "p95_seconds": round(times[math.ceil(len(times) * 0.95) - 1], 3),
        "passed_per_minute": round(60 * passed / sum(times), 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument(
        "--general",
        action="store_true",
        help="Send each synthetic scene as one General chat request",
    )
    parser.add_argument("language", choices=["ja", "en"])
    parser.add_argument("--port", type=int, default=18087)
    parser.add_argument("--full", action="store_true", help="200 lines instead of 16")
    args = parser.parse_args()
    if not args.model.strip() or not 1 <= args.port <= 65535:
        parser.error("Supply a model ID and a local port")
    if not args.general and args.model not in ("hy-mt3-1.8b", "hy-mt3-7b"):
        parser.error("Use --general for a chat model")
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
        create = client.chat.completions.create
        run = (
            general(data, args.model, create, str(client.base_url).rstrip("/"))
            if args.general
            else measure(data, args.model, create)
        )
        try:
            for row in run:
                print(json.dumps(row, ensure_ascii=False), flush=True)
                rows.append(row)
        except ConnectionError as exc:
            parser.error(f"{exc} Saved {len(rows)} lines without a summary.")
    print(
        json.dumps(
            {"requested_model": args.model, "language": args.language, **summary(rows)}
        )
    )


if __name__ == "__main__":
    main()
