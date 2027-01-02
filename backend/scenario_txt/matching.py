"""Read-only comparison against a hash-verified Assistant-led translation plan."""

from collections import Counter

from dazedtl.settings.language_pair import run_source
from dazedtl.translation import requests
from dazedtl.translation.results import Results


def preview(store, project_id, result, offset, size):
    latest = next(
        (
            job
            for job in store.list(project_id)
            if job["kind"] == "translation"
            and job.get("method") in (None, "len")
            and not job.get("superseded")
        ),
        None,
    )
    view = {
        "size": size,
        "plan_id": "",
        "plan_sha256": "",
        "counts": {},
        "rows": [],
        "offset": offset,
        "total": len(result["lines"]),
    }
    if not latest:
        return view
    job, plan = store.load(latest["id"], project_id)
    view.update(plan_id=job["id"], plan_sha256=job["plan_sha256"])
    index = {}
    needed = {line["id"] for line in result["lines"]}
    results = Results(plan["source"])
    for request in plan["requests"]:
        relevant = needed.intersection(request["sources"])
        if not relevant:
            continue
        ctx = request["context"]
        fingerprint = request["fingerprint"]
        if requests.logical_request(request, ctx)["fingerprint"] != fingerprint:
            raise ValueError("The saved request fingerprint does not match.")
        locked = (
            job["states"][request["id"]]["state"] == "accepted"
            or results.get(request) is not None
        )
        cfg = plan["configuration"]
        pair = (
            ctx.get("source_language") or run_source(cfg),
            ctx.get("target_language") or cfg["language"],
        )
        for key in relevant:
            index[key] = None if key in index else (request, locked, pair)
    counts = Counter()
    pair = (result["languages"]["source"], result["languages"]["target"])
    for i, line in enumerate(result["lines"]):
        key = line["id"]
        entry = index.get(key)
        planned = request_id = fingerprint = ""
        if entry is None:
            status = "ambiguous" if key in index else "missing"
        else:
            req, locked, languages = entry
            planned = req["sources"][key]
            request_id = req["id"]
            fingerprint = req["fingerprint"]
            if locked:
                status = "accepted"
            elif languages != pair:
                status = "language"
            elif planned != line["source"]:
                status = "changed"
            elif req["context"].get("speakers", {}).get(key) != line.get("speaker"):
                status = "speaker"
            else:
                status = "exact"
        counts[status] += 1
        if offset <= i < offset + size:
            view["rows"].append(
                {
                    "id": key,
                    "source": line["source"],
                    "translation": line["translation"],
                    "planned": planned,
                    "status": status,
                    "request_id": request_id,
                    "fingerprint": fingerprint,
                }
            )
    view["counts"] = dict(counts)
    return view
