"""Measure Hy-MT3, PLaMo or General on bundled synthetic scenes only."""

import argparse
import json
import math
import statistics
import time
from itertools import groupby
from pathlib import Path

import openai
from dazedtl.compatibility import hy_mt3, plamo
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


def _final_text(response):
    choices = getattr(response, "choices", None)
    choice = choices[0] if choices else None
    content = getattr(getattr(choice, "message", None), "content", None)
    if (
        getattr(choice, "finish_reason", None) != "stop"
        or not isinstance(content, str)
        or not content.strip()
    ):
        raise ValueError("Incomplete translation response")
    return content


def measure(data, model, create, *, adapter=hy_mt3):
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
            params = adapter.document(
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
                _final_text(response)
                return response

            started = time.monotonic()
            text = None
            try:
                result = adapter.send(params, recorded)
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
                    limit = plamo.PAIRS if adapter is plamo else 2
                    history = [*history, (source, text)][-limit:]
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
            content = _final_text(response)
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


def series(folder, data, run, *, model, language, profile, endpoint):
    """Keep earlier complete runs and the unfinished rows if a call fails."""
    folder.mkdir()
    warm = next(run({**data, "lines": data["lines"][:1]}))
    if warm["reason"]:
        raise ValueError(f"Warm-up failed: {warm['reason']}")
    server = warm["server_model"]
    if not isinstance(server, str) or not server.strip():
        raise ValueError("Warm-up did not identify the server model")
    runs = []
    for number in range(1, 4):
        rows = []
        with (folder / f"run-{number}.jsonl").open("x", encoding="utf-8") as output:
            for row in run(data):
                if row["server_model"] != server:
                    raise ValueError(f"Server model changed or missing in run {number}")
                print(json.dumps(row, ensure_ascii=False), file=output, flush=True)
                rows.append(row)
            if len(rows) != len(data["lines"]):
                raise ValueError(f"Incomplete run {number}")
            info = {
                "requested_model": model,
                "language": language,
                "profile": profile,
                **summary(rows),
            }
            print(json.dumps(info), file=output)
            runs.append(info)
    report = {
        "profile": profile,
        "requested_model": model,
        "server_model": server,
        "language": language,
        "endpoint": endpoint,
        "warmup_seconds": warm["seconds"],
        "runs": runs,
        "median_passed_per_minute": statistics.median(
            r["passed_per_minute"] for r in runs
        ),
    }
    with (folder / "series.json").open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument(
        "--plamo",
        action="store_true",
        help="Use PLaMo 3 Translate with the supplied model ID",
    )
    parser.add_argument(
        "--series",
        type=Path,
        help="Warm up once, then write three separate runs in a new directory",
    )
    profiles.add_argument(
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
    if (
        not args.general
        and not args.plamo
        and args.model not in ("hy-mt3-1.8b", "hy-mt3-7b")
    ):
        parser.error("Use --general for a chat model or --plamo for PLaMo 3 Translate")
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
        endpoint = str(client.base_url).rstrip("/")
        profile = (
            "general" if args.general else "plamo3" if args.plamo else "hy-mt3-dense"
        )

        def run(sample):
            if args.general:
                return general(sample, args.model, create, endpoint)
            return measure(
                sample, args.model, create, adapter=plamo if args.plamo else hy_mt3
            )

        if args.series:
            try:
                series(
                    args.series,
                    data,
                    run,
                    model=args.model,
                    language=args.language,
                    profile=profile,
                    endpoint=endpoint,
                )
            except (OSError, ValueError) as exc:
                parser.error(str(exc))
            return
        try:
            for row in run(data):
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
