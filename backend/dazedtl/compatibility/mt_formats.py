"""Select a format once for new runs. Resume from the saved version only."""

from dazedtl.translation.refusals import POLICY as REFUSAL_POLICY

from . import hy_mt3, plamo

_PROFILES = {"plamo3": plamo, "hy-mt3-dense": hy_mt3}


def resolve(protocol: str, model: str, profile: str = "auto") -> dict:
    if profile == "general":
        return {"refusalRetry": REFUSAL_POLICY}
    if profile == "auto":
        if protocol == "openai":
            for adapter in _PROFILES.values():
                if adapter.named(model):
                    return {"requestFormat": adapter.POLICY}
        return {"refusalRetry": REFUSAL_POLICY}
    if protocol != "openai" or profile not in _PROFILES:
        raise ValueError("Unsupported translation profile or connection protocol.")
    if _PROFILES[profile] is hy_mt3:
        hy_mt3.checked_model(model)
    return {"requestFormat": _PROFILES[profile].POLICY}


def live_reason(connection, model):
    """Explain the effective profile before either workflow offers Batch."""
    options = connection["model_options"].get(model, {})
    try:
        policy = resolve(
            connection["protocol"], model, options.get("translationProfile", "auto")
        )
    except ValueError as error:
        # Keep the model picker usable for an unsupported model such as 30B.
        return str(error)
    adapter = adapter_for(policy.get("requestFormat"))
    if adapter is hy_mt3:
        return "New runs use the Hy-MT3 format (Live only). Choose General in Translation defaults for the usual LLM prompt."
    if adapter is plamo:
        return "PLaMo 3 Translate uses Live only."
    return ""


def adapter_for(policy: str | None):
    if policy is None:
        return None
    for adapter in _PROFILES.values():
        if policy == adapter.POLICY:
            return adapter
    raise ValueError("This run's saved request format is unsupported.")


def check_pair(policy, source, target):
    if adapter_for(policy.get("requestFormat")) is hy_mt3:
        hy_mt3.check_pair(source, target)


def document_adapter(params):
    if isinstance(params, dict) and "format" in params and "lines" in params:
        adapter = adapter_for(params.get("format"))
        if adapter is None:
            raise ValueError("Missing request format.")
        return adapter
    return None


def sources(params):
    return dict(params["lines"]) if document_adapter(params) else None


def guided_request(adapter, arguments, allowance=None):
    """The document for a Guided request, from the arguments its engine
    builder (buildOpenAIRequest) was called with: the lines of its JSON
    payload, read past any retry note before it, which a translation model would translate,
    its preceding source and the English already delivered for it, and its
    matched glossary. Its instructions stay out; the model translates only the source."""
    from util.languages import active_source, active_target
    from util.translation import CONTEXT_SOURCE, _request_context_parts

    from .process_view import source_values

    lines = source_values({"messages": [{"content": arguments["user"]}]})
    if not lines:
        raise ValueError("This translation request holds no lines to translate.")
    context, _instructions = _request_context_parts(
        arguments.get("history"), arguments.get("context_kind", CONTEXT_SOURCE)
    )
    return adapter.document(
        lines,
        model=arguments["model"],
        source=active_source(),
        target=active_target(),
        vocab_text=arguments.get("vocab_text", ""),
        context=context,
        delivered=arguments.get("delivered_context"),
        allowance=allowance,
    )


LAYER = "mt-format"


def send(adapter, params, client):
    """Keep local text on the selected server, including on HTTP 307/308.

    Guided supplies the SDK module and Manual an isolated client. Use a
    private transport for this document without mutating either client.
    """
    from dazedtl.settings.providers import local

    endpoint = str(getattr(client, "base_url", "") or "")
    if not endpoint or not local(endpoint):
        return adapter.send(params, client.chat.completions.create)

    import openai

    with openai.OpenAI(
        base_url=endpoint,
        api_key=client.api_key,
        organization=client.organization,
        timeout=client.timeout,
        max_retries=0,
        http_client=openai.DefaultHttpxClient(trust_env=False, follow_redirects=False),
    ) as direct:
        return adapter.send(params, direct.chat.completions.create)


def configure(translation, policy):
    """Layers a Guided worker's sending and estimating over the engine for a
    run frozen with a translation format, *policy*; None takes the layers out. The
    run's builder (request_parameters.configure_builders) makes each request
    a document, which these send and count; other requests pass through."""
    adapter = adapter_for(policy)
    if adapter is None:
        translation.sendChatCompletion.remove(LAYER)
        translation.requestTokens.remove(LAYER)
        return

    def sending(native, params):
        current = document_adapter(params)
        if current is None:
            return native(params)
        if current is not adapter:
            raise ValueError("This document does not match the saved request format.")
        result = send(adapter, params, translation.openai)
        return translation._AnthropicCompat(
            result["text"], result["prompt_tokens"], result["completion_tokens"], 0, 0
        )

    def counting(native, system, vocab_text, user, history, instructions):
        params = guided_request(
            adapter,
            {"user": user, "history": history, "vocab_text": vocab_text, "model": ""},
        )
        return [
            translation.approximate_tokens(adapter.sent_text(params)),
            sum(
                translation.output_allowance(translation.approximate_tokens(line))
                for line in params["lines"].values()
            ),
        ]

    translation.sendChatCompletion.layer(LAYER, sending)
    translation.requestTokens.layer(LAYER, counting)
