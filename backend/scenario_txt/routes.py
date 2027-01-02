"""Resolve each TXT role once, keeping credentials in the backend."""

import ipaddress
from dataclasses import dataclass, field

import httpx
from dazedtl.settings import providers

from .expenses import Meter

DEFAULT_MODEL = "gemma4-26b"
QWEN_MODEL = "qwen4-35b-a3b-ud-iq4_xs"
ROLES = ("analyst", "translator", "editor", "checker", "arbiter")


@dataclass(frozen=True)
class Route:
    url: str
    model: str
    json_mode: bool
    headers: dict = field(repr=False)
    local: bool
    meter: Meter | None = field(default=None, repr=False, compare=False)

    def request(self, client, body):
        payload = {**body, "model": self.model}
        if not self.json_mode:
            payload.pop("response_format", None)
        if self.local and self.model in (DEFAULT_MODEL, QWEN_MODEL):
            payload.update(
                temperature=0.1,
                max_tokens=body.get("max_tokens", 6000),
                chat_template_kwargs={"enable_thinking": False},
            )
        # The job shares a transport, never an authenticated session.
        client.cookies.clear()
        response = client.post(
            self.url, headers=self.headers, json=payload, follow_redirects=False
        )
        if self.meter is not None:
            self.meter.record(payload, response)
        response.raise_for_status()
        secret = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if secret and secret in response.text:
            raise ValueError("Provider echoed credentials.")
        return response


def resolve_one(settings, config, revision):
    if not settings.adapter.allow_providers:
        raise ValueError("TXT providers are unavailable in offline mode.")
    model = config["model"].strip()
    if not model or config["role"] not in ROLES:
        raise ValueError("Choose a model for every TXT role.")
    identity = config["connection_id"]
    if identity:
        if config["endpoint"] or config["secret"]:
            raise ValueError("A saved connection cannot override the address or key.")
        state = settings._read()
        settings._revision(state, revision)
        conn = settings._connection(state, identity)
        if not settings._configured(conn) or conn["protocol"] != "openai":
            raise ValueError("Choose a configured OpenAI-compatible connection.")
    else:
        secret = config["secret"].strip()
        conn = {
            "protocol": "openai",
            "provider": "custom",
            "endpoint": config["endpoint"],
            "secret": secret,
            "keyless": not secret,
        }
    base = providers.endpoint(providers.address(conn)).rstrip("/")
    try:
        url = httpx.URL(base)
        if not url.host or "\\" in base or any(c.isspace() for c in base):
            raise ValueError("Invalid address.")
    except (ValueError, httpx.InvalidURL) as exc:
        raise ValueError("Check the API base URL.") from exc
    if url.host == "localhost":
        url = url.copy_with(host="127.0.0.1")
    try:
        local = ipaddress.ip_address(url.host).is_loopback
    except ValueError:
        local = False
    if not local and url.scheme != "https":
        raise ValueError("Use HTTPS outside localhost.")
    if not conn["keyless"] and not all("!" <= c <= "~" for c in conn["secret"]):
        raise ValueError("Check the API key.")
    return Route(
        str(url) + "/chat/completions",
        model,
        config["json_mode"],
        providers._headers(conn),
        local,
    )


def resolve(settings, configs, revision):
    if len(configs) != len(ROLES) or {c["role"] for c in configs} != set(ROLES):
        raise ValueError("Choose all five TXT roles exactly once.")
    return {c["role"]: resolve_one(settings, c, revision) for c in configs}
