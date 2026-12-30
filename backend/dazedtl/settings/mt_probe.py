"""One fixed translation on a saved loopback server, outside the engine lock."""

import ipaddress

import httpx

from dazedtl.compatibility import mt_formats

from . import providers

_SAMPLES = {"Japanese": "戻る", "English": "Back"}


def destination(connection):
    if connection["protocol"] != "openai" or connection["provider"] not in (
        "custom",
        "lmstudio",
    ):
        return None
    try:
        url = httpx.URL(providers.endpoint(providers.address(connection)))
        if url.host == "localhost":
            url = url.copy_with(host="127.0.0.1")
        if not ipaddress.ip_address(url.host).is_loopback:
            return None
    except ValueError, httpx.InvalidURL:
        return None
    return str(url).rstrip("/") + "/chat/completions"


def run(settings, connection_id, model, source, target, revision):
    if not settings.adapter.allow_providers:
        raise ValueError("Translation checks are unavailable in offline mode.")
    state = settings._read()
    settings._revision(state, revision)
    connection = settings._connection(state)
    if (
        not settings._configured(connection)
        or connection_id != state["active"]
        or not model
        or model != connection["model"]
    ):
        raise ValueError("Save the active connection and model first.")
    url = destination(connection)
    if not url:
        raise ValueError("Use Compare for servers outside this computer.")
    if source not in _SAMPLES or target != "Russian":
        raise ValueError("Choose Japanese or English into Russian for this check.")
    options = connection["model_options"].get(model, {})
    policy = mt_formats.resolve(
        connection["protocol"], model, options.get("translationProfile", "auto")
    )
    adapter = mt_formats.adapter_for(policy.get("requestFormat"))
    sample = _SAMPLES[source]
    if adapter:
        params = adapter.document(
            {"1": sample}, model=model, source=source, target=target, allowance=128
        )
        body = adapter.call(params, sample)
    else:
        body = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": f"Translate from {source} into Russian. Output only the translation.\n\n{sample}",
                }
            ],
            "max_tokens": 128,
        }
    result = {
        "profile": policy.get("requestFormat", "general"),
        "sample": sample,
        "translation": "",
        "status": "failed",
        "message": "The server did not return a complete translation.",
    }
    headers = {}
    secret = connection["secret"]
    if secret and not connection["keyless"]:
        headers["Authorization"] = "Bearer " + secret
    try:
        with httpx.Client(
            timeout=60, trust_env=False, follow_redirects=False
        ) as client:
            response = client.post(url, json=body, headers=headers)
        if response.status_code == 401:
            return {
                **result,
                "message": "Authentication failed (401). Check the saved key.",
            }
        if response.status_code != 200:
            return {
                **result,
                "message": f"Generation failed (HTTP {response.status_code}).",
            }
        choice = response.json()["choices"][0]
        text = choice["message"]["content"]
        if (
            choice.get("finish_reason") not in (None, "stop")
            or not isinstance(text, str)
            or not text.strip()
            or (secret and secret in text)
        ):
            return result
    except httpx.HTTPError:
        return {
            **result,
            "status": "unavailable",
            "message": "The local server did not respond.",
        }
    except KeyError, IndexError, TypeError, ValueError:
        return result
    return {**result, "status": "ok", "message": "", "translation": text.strip()}


def txt_server(settings, connection_id, model, revision, confirmed):
    """Recheck the exact saved choice the user saw before sending scenario text."""
    import re

    if confirmed is not True or not settings.adapter.allow_providers:
        raise ValueError("Confirm local analysis while online.")
    state = settings._read()
    settings._revision(state, revision)
    active = settings._connection(state)
    if (
        not settings._configured(active)
        or connection_id != state["active"]
        or not model
        or model != active["model"]
        or not active["keyless"]
    ):
        raise ValueError("Choose a saved keyless local model first.")
    endpoint = destination(active)
    match = re.fullmatch(
        r"http://127[.]0[.]0[.]1:([0-9]+)/v1/chat/completions", endpoint or ""
    )
    if not match or not 1 <= int(match[1]) <= 65535:
        raise ValueError("Choose http://127.0.0.1:PORT/v1 on this computer.")
    profile = active["model_options"].get(model, {}).get("translationProfile", "auto")
    if mt_formats.resolve(active["protocol"], model, profile).get("requestFormat"):
        raise ValueError("Use a chat model with the General profile for TXT analysis.")
    return int(match[1])
