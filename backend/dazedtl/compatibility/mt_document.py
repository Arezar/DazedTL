"""Shared operations for line-by-line translation documents."""

import json


def glossary(vocab_text, valid):
    """The approved terms in a request's matched glossary text, as
    ``[source, target]`` pairs, each source alias its own pair. The SFX
    reference that may follow it holds suggestions, not approved terms."""
    from util.prompt_pair import SFX_HEADING
    from util.translation import parseVocabWithCategories
    from util.vocab import split_vocab_source_aliases

    text = str(vocab_text or "").split(SFX_HEADING, 1)[0]
    pairs = []
    for term, _line, _category in parseVocabWithCategories(text):
        if not isinstance(term, tuple):
            continue
        source, target = (str(item).strip() for item in term)
        if not valid(target):
            continue
        for alias in split_vocab_source_aliases(source) or [source]:
            alias = alias.strip()
            if valid(alias) and [alias, target] not in pairs:
                pairs.append([alias, target])
    return pairs


def context_pairs(context, delivered, valid):
    """The preceding scene as ``[source, translation or None]`` pairs: its
    source lines, each with the translation already delivered for it when
    *delivered* lines up with them."""
    from util.translation import _context_items

    sources = (
        list(context) if isinstance(context, (list, tuple)) else _context_items(context)
    )
    english = (
        list(delivered)
        if isinstance(delivered, (list, tuple)) and len(delivered) == len(sources)
        else [None] * len(sources)
    )
    pairs = []
    for source, translation in zip(sources, english, strict=True):
        if not valid(source):
            continue
        pairs.append([source, translation if valid(translation) else None])
    return pairs


def with_delivered(params, english, valid):
    """*params* with the translation already delivered for the last lines
    of its preceding context, *english*, so those lines go as pairs."""
    context = [list(pair) for pair in params["context"]]
    english = list(english)[-len(context) :] if context else []
    start = len(context) - len(english)
    for offset, text in enumerate(english):
        if valid(text):
            context[start + offset][1] = text
    return {**params, "context": context}


def send(params, create, call, valid, *, strict=False):
    """Translates the document *params* with the chat client's *create*, one
    line after another, and answers as an OpenAI-protocol Live result: the
    translations as a JSON object by reply key in ``text``, with every call's
    usage added up. Unless strict, a blank reply stays blank, for the
    run's validation to reject, and never becomes an earlier pair, which the
    template would refuse. The first error is raised as the client raised
    it, so the run reads its status as any request's."""
    replies, earlier = {}, []
    prompt = completion = 0
    for key, line in params["lines"].items():
        body = call(params, line, earlier)
        if "extra_body" in params:
            # Both builders freeze OpenRouter's selected host on the document.
            body["extra_body"] = params["extra_body"]
        response = create(**body)
        choice = response.choices[0] if response.choices else None
        message = choice.message if choice else None
        text = getattr(message, "content", None) or ""
        if strict and getattr(choice, "finish_reason", None) not in (None, "stop"):
            raise ValueError(f"Incomplete translation for line {key}.")
        if strict and not valid(text):
            raise ValueError(f"Empty translation for line {key}.")
        usage = getattr(response, "usage", None)
        prompt += int(getattr(usage, "prompt_tokens", 0) or 0)
        completion += int(getattr(usage, "completion_tokens", 0) or 0)
        replies[key] = text
        if valid(text):
            earlier.append([line, text])
    # The shape of any OpenAI-protocol Live result (batch_providers
    # openai_usage); a local server caches and thinks nothing it bills.
    return {
        "text": json.dumps(replies, ensure_ascii=False),
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "thinking_tokens": 0,
    }


def sent_text(params, call):
    """The text of every call a document sends, each line's source standing
    in for its translation, which estimates count."""
    earlier, calls = [], []
    for line in params["lines"].values():
        calls.append(
            json.dumps(call(params, line, earlier)["messages"], ensure_ascii=False)
        )
        earlier.append([line, line])
    return "\n".join(calls)
