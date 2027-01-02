"""Use the same extracted scene and glossary for all comparison candidates."""

from collections import Counter
from itertools import batched
from time import perf_counter

import httpx
from dazedtl.system import write_json

from . import codec, collection, context, generation, glossary, library, qwen, vndb
from .expenses import tokens
from .pipeline import _content, _digest, _issues, _read
from .progress import SceneProgress


def documents(root, source):
    for name, file in collection._files(root).items():
        raw = file.read_bytes()
        try:
            doc, layout = codec.extract(
                raw, collection._scene(name), source=source, inline_codes=True
            )
        except ValueError:
            yield name, None, None, ""
            continue
        yield name, doc, layout, _digest(layout)


def prepare(doc, memory, cards):
    review = {
        "cast": vndb.match(cards, [r.get("speaker") for r in doc["lines"]]),
        "candidates": [],
        "input": glossary._fingerprint(doc),
        "version": 1,
    }
    context.apply_memory(doc, review, memory)
    review["preceding"] = {doc["lines"][0]["scene"]: memory["history"]}
    return glossary.approved(doc, review), review


def references(path):
    if not path:
        return []
    value = _read(path)
    if value.get("version") != 1 or not isinstance(value.get("characters"), list):
        raise ValueError("Choose a VNDB export.")
    return value["characters"]


def estimate(root, language, path, metadata, meters):
    limits = generation.settings(library.state(path).get("limits"))
    memory = library.memory(path, language, root)
    cards = references(metadata)
    speakers = Counter()
    scenes = []
    skipped = 0
    prompts = {
        key: tokens(prompt) + tokens(generation.HINT)
        for key, prompt in {
            "analyst": qwen.ANALYST,
            "translator": qwen.TRANSLATOR,
            **context.EDITORS,
            **{kind + "_judge": qwen.arbiter_prompt(kind) for kind in context.EDITORS},
            "checker": qwen.CHECKER,
            "arbiter": qwen.ARBITER,
        }.items()
    }
    for name, doc, _layout, signature in documents(root, language):
        if not doc or not doc["lines"]:
            skipped += 1
            continue
        speakers.update(r["speaker"] for r in doc["lines"] if r.get("speaker"))
        doc, review = prepare(doc, memory, cards)
        review["limits"] = limits
        scene_tokens = tokens([[r.get("speaker"), r["source"]] for r in doc["lines"]])
        for group in batched(doc["lines"], min(24, limits["batch"])):
            rows = [
                {
                    "id": i,
                    "source": r["source"],
                    "speaker": r.get("speaker"),
                    "kind": r["kind"],
                }
                for i, r in enumerate(group, 1)
            ]
            meters["analyst"].add(
                prompts["analyst"]
                + min(scene_tokens, limits["window"] // 2)
                + tokens(rows)
                + tokens(memory["terms"])
                + tokens(review["cast"])
                + tokens(memory["history"])
                + 30,
                90 + 28 * len(rows),
                True,
            )
        incoming = outgoing = 0
        for batch, packet in qwen.packets(doc, review):
            # Approximate Russian length, JSON envelope and optional edits.
            n = len(batch)
            source_tokens = sum(tokens(r["source"]) for r in batch)
            target = round(source_tokens * 1.35)
            # Planning must also handle batches that will split at runtime.
            base = min(limits["window"], tokens(packet) + 16)
            sent = base + prompts["translator"]
            received = target + 14 * n + 6
            meters["translator"].add(sent, received, True)
            incoming += sent
            outgoing += received
            for key, overhead in (("grammar", 30), ("style", 30), ("checker", 55)):
                meters["editor" if key in context.EDITORS else key].add(
                    base + target + prompts[key],
                    6 + round(0.2 * (target + overhead * n)),
                    True,
                )
            # Two comparisons per editing pass and one semantic review.
            for judge in (
                "grammar_judge",
                "grammar_judge",
                "style_judge",
                "style_judge",
                "arbiter",
            ):
                fraction = 0.1 if judge == "arbiter" else 0.2
                meters["arbiter"].add(
                    prompts[judge]
                    + tokens(packet["context"])
                    + min(scene_tokens, limits["window"] // 2)
                    + round(fraction * (base + 2 * target))
                    + 60,
                    6 + round(fraction * n * 30),
                    True,
                )
        scenes.append(
            {
                "file": name,
                "signature": signature,
                "lines": len(doc["lines"]),
                "incoming": incoming,
                "outgoing": outgoing,
            }
        )
    if not scenes:
        raise ValueError("No supported scenario lines in the selected folder.")
    matched = vndb.match(cards, speakers)
    return {
        "scenes": scenes,
        "skipped": skipped,
        "usage": [m.summary() for m in meters.values()],
        "speakers": [
            {"speaker": k, "lines": n, "name": matched.get(k, {}).get("name") or ""}
            for k, n in speakers.most_common()
        ],
    }


def compare(
    root,
    language,
    path,
    metadata,
    folder,
    client,
    routes,
    scene,
    signature,
    progress,
    *,
    report_progress=lambda _v: None,
):
    found = next((item for item in documents(root, language) if item[0] == scene), None)
    if not found or not found[1] or not signature or found[3] != signature:
        raise ValueError(
            "Scene changed. Refresh the estimate and choose a scene again."
        )
    _, doc, layout, _ = found
    doc, review = prepare(
        doc, library.memory(path, language, root), references(metadata)
    )
    review["limits"] = generation.settings(library.state(path).get("limits"))
    rows = [
        {
            "source": r["source"],
            "speaker": r.get("speaker") or "",
            "translations": [],
            "flags": [],
        }
        for r in doc["lines"]
    ]
    report = {"file": scene, "models": [], "rows": rows}
    folder.mkdir()
    tracker = SceneProgress(doc, {layout["file_id"]: scene}, report_progress)
    for label, route in routes.items():
        tracker.reset()
        progress("Comparing " + label)
        cache = folder / label
        cache.mkdir()

        def send(body, route=route):
            return qwen.retry_structured(lambda: _content(route.request(client, body)))

        start = perf_counter()
        error = ""
        results = []
        try:
            result = qwen.translate(
                doc, review, cache, send, route.model, tracker=tracker
            )
            issues = _issues(result, {"files": {scene: {"layout": layout}}})
            for r, flags in qwen.scene_risks(result["lines"]):
                if r["id"] in issues:
                    flags.append(str(issues[r["id"]]))
                results.append((r["translation"], ", ".join(flags)))
            write_json(cache / "translation.json", result)
        except httpx.HTTPStatusError as exc:
            error = f"HTTP {exc.response.status_code}"
        except httpx.HTTPError:
            error = "Connection failed"
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            IndexError,
            qwen.StructuredOutputError,
        ):
            error = "Invalid or incomplete translation"
        if error:
            results = [("", "")] * len(rows)
        report["models"].append(
            {
                "label": label,
                "model": route.model,
                "error": error,
                "seconds": round(perf_counter() - start, 2),
                "flagged": sum(bool(flags) for _, flags in results),
            }
        )
        for row, (translation, flags) in zip(rows, results, strict=True):
            row["translations"].append(translation)
            row["flags"].append(flags)
        write_json(folder / "comparison.json", report)
    return report
