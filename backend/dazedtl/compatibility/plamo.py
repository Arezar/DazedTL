"""PLaMo 3 Translate's request format, for both methods' API runs.

PLaMo 3 Translate (pfnet/plamo-3-translate-*) is a translation model, not an
instruction follower: its chat template (the GGUF's tokenizer.chat_template,
which LM Studio and llama.cpp render) takes optional leading system messages,
then strictly alternating user and assistant messages ending with a user
message, and refuses tools, empty text and its own ``<|plamo:`` tokens. A
system message whose first line is ``[plamo-translate]`` carries settings
(``target_lang=``, ``source_lang=``, ``glossary=SOURCE => TARGET``) up to a
``---`` line; the rest of the system text is passive reference context. The
model translates the last user message and nothing else, so a run on it sends
no instructions, JSON or schema.

A request is a *document*: the lines of one logical request with the run's
languages, the matched glossary and the preceding scene. ``send`` translates
its lines one after another, each with the earlier source and translation
pairs, and answers ``{key: translation}`` as JSON, so each method's reply
parser and validation read it as they read any provider's. A run freezes the
format (``POLICY``) when its model is named PLaMo 3 Translate (``named``).
"""

import re

from . import mt_document

POLICY = "plamo-translate-v1"
# Earlier source and translation pairs each line is sent with.
PAIRS = 10
# The most a line's reply may take; a line of game text needs far fewer.
LINE_TOKENS = 1024
_NAMED = re.compile(r"(?:^|/)plamo-3-translate(?:[-_.@:]|$)")
_RESERVED = "<|plamo:"


def named(model):
    """Whether the model ID *model* names PLaMo 3 Translate, such as
    plamo-3-translate-8b or pfnet/plamo-3-translate-0.8b."""
    return bool(_NAMED.search(str(model or "").strip().lower()))


def code(language):
    """PLaMo's code for *language*: its lowercase BCP 47 language and
    script, such as en, ja or zh-hans, without a region, which PLaMo's
    template refuses."""
    from dazedtl.languages import tag

    value = tag(language)
    if not value:
        raise ValueError(f"PLaMo 3 Translate has no language code for {language}.")
    parts = value.lower().split("-")
    if len(parts) > 1 and len(parts[1]) == 4 and parts[1].isalpha():
        return f"{parts[0]}-{parts[1]}"
    return parts[0]


def _text(value):
    """Whether *value* is text PLaMo's template takes: not blank by its
    whitespace rule and free of its reserved tokens."""
    return (
        isinstance(value, str)
        and bool(value.strip(" \t\r\n"))
        and _RESERVED not in value
    )


def _setting(value):
    """Whether *value* fits on one ``glossary=`` settings line."""
    return (
        _text(value) and "\n" not in value and "\r" not in value and "=>" not in value
    )


def document(
    lines,
    *,
    model,
    source,
    target,
    vocab_text="",
    context=(),
    delivered=None,
    allowance=None,
):
    """One logical request in PLaMo's format: *lines* by reply key, the
    run's *source* and *target* languages, the approved terms of the matched
    glossary, the preceding *context* with the *delivered* translation of
    it, and the run's output allowance. It is plain JSON, which a run's
    ledger records and Save diagnostics writes out."""
    lines = {str(key): value for key, value in dict(lines).items()}
    for key, text in lines.items():
        if not _text(text):
            raise ValueError(
                f"PLaMo 3 Translate can't take line {key}: it is empty or holds the model's reserved tokens."
            )
    return {
        "format": POLICY,
        "model": str(model),
        "temperature": 0,
        "allowance": allowance,
        "languages": [code(source), code(target)],
        "glossary": mt_document.glossary(vocab_text, _setting),
        "context": mt_document.context_pairs(context, delivered, _text),
        "lines": lines,
    }


def with_delivered(params, english):
    return mt_document.with_delivered(params, english, _text)


def _limit(line, allowance):
    from util.translation import approximate_tokens

    limit = min(LINE_TOKENS, max(128, 4 * approximate_tokens(line)))
    return min(limit, allowance) if allowance else limit


def call(params, line, earlier=()):
    """The chat request that translates *line* of the document *params*,
    after this request's *earlier* lines and their translations."""
    source, target = params["languages"]
    settings = ["[plamo-translate]", f"target_lang={target}", f"source_lang={source}"]
    settings += [
        f"glossary={term} => {translation}"
        for term, translation in params["glossary"]
        if term in line
    ]
    unpaired = [text for text, translation in params["context"] if translation is None]
    if unpaired:
        settings += ["---", "\n".join(unpaired)]
    paired = [pair for pair in params["context"] if pair[1] is not None]
    messages = [{"role": "system", "content": "\n".join(settings)}]
    for text, translation in (paired + [list(pair) for pair in earlier])[-PAIRS:]:
        messages += [
            {"role": "user", "content": text},
            {"role": "assistant", "content": translation},
        ]
    messages.append({"role": "user", "content": line})
    return {
        "model": params["model"],
        "messages": messages,
        "temperature": params["temperature"],
        "max_tokens": _limit(line, params.get("allowance")),
    }


def send(params, create):
    return mt_document.send(params, create, call, _text)


def sent_text(params):
    return mt_document.sent_text(params, call)
