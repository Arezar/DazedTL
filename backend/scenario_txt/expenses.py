"""Offline planning and per-role usage accounting for Chat Completions."""

import json
import math
import os
from functools import cache
from pathlib import Path


@cache
def encoder():
    import tiktoken

    tables = Path(__file__).resolve().parents[1] / "dazedtl/engine/data/tokenizers"
    directory = os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(tables))
    if (
        not directory
        or not (Path(directory) / "9b5ad71b2ce5302211f9c61530b329a4922fc6a4").is_file()
    ):
        return None
    return tiktoken.get_encoding("cl100k_base")


def tokens(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    enc = encoder()
    return len(enc.encode_ordinary(text)) if enc else math.ceil(len(text.encode()) / 3)


def prices(settings, config, revision):
    model = config["model"].strip()
    defaults = {}
    if config["connection_id"]:
        state = settings._read()
        settings._revision(state, revision)
        conn = settings._connection(state, config["connection_id"])
        if not conn:
            raise ValueError("Refresh the saved connections.")
        options = conn.get("model_options", {}).get(model, {})
        if options.get("pricing") == "custom":
            defaults = options
        elif hasattr(settings, "connection_defaults"):
            defaults = settings.connection_defaults(conn, model, cached_only=True) or {}
    rates = []
    for field, key in (("input_rate", "inputRate"), ("output_rate", "outputRate")):
        raw = config.get(field, "").strip() or defaults.get(key)
        if raw is None:
            rates.append(None)
            continue
        try:
            rate = float(raw)
            if not math.isfinite(rate) or not 0 <= rate <= 1e9:
                raise ValueError
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "Enter non-negative USD rates per million tokens."
            ) from exc
        rates.append(rate)
    return rates


class Meter:
    def __init__(self, role, model, rates):
        self.role = role
        self.model = model
        self.rates = rates
        self.requests = self.incoming = self.outgoing = self.estimated = 0

    def add(self, incoming, outgoing, estimated):
        self.requests += 1
        self.incoming += incoming
        self.outgoing += outgoing
        self.estimated += int(estimated)

    def record(self, payload, response):
        try:
            data = response.json()
            usage = data.get("usage") or {}
            incoming = usage.get("prompt_tokens", usage.get("input_tokens"))
            outgoing = usage.get("completion_tokens", usage.get("output_tokens"))
            if all(type(n) is int and n >= 0 for n in (incoming, outgoing)):
                self.add(incoming, outgoing, False)
                return
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        except ValueError, AttributeError, IndexError, TypeError, KeyError:
            content = ""
        self.add(tokens(payload["messages"]), tokens(content or ""), True)

    def summary(self):
        a, b = self.rates
        cost = (
            None
            if a is None or b is None
            else (a * self.incoming + b * self.outgoing) / 1_000_000
        )
        return {
            "role": self.role,
            "model": self.model,
            "requests": self.requests,
            "incoming": self.incoming,
            "outgoing": self.outgoing,
            "estimated": self.estimated,
            "cost": cost,
            "input_rate": a,
            "output_rate": b,
        }
