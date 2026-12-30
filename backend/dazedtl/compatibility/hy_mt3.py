"""Tencent Hy-MT3 dense v1. Only portable Chat Completions fields."""

import re

from . import mt_document

POLICY = "hy-mt3-dense-v1"
_MODEL = re.compile(
    r"(?:[\w.-]+/)?hy-mt3-(1\.8b|7b|30b-a3b)(?:-gguf)?"
    r"(?:[-_.@:]i?q\d(?:_[a-z0-9]+)*)?(?:\.gguf)?",
    re.IGNORECASE,
)


def checked_model(model):
    match = _MODEL.fullmatch(str(model or "").strip())
    if match and match[1].lower() == "30b-a3b":
        raise ValueError(
            "Hy-MT3 30B-A3B has no verified profile. Choose General explicitly."
        )
    return match


def named(model):
    return bool(checked_model(model))


def check_pair(source, target):
    if source not in ("Japanese", "English") or target != "Russian":
        raise ValueError("Hy-MT3 requires Japanese or English into Russian.")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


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
    check_pair(source, target)
    lines = {str(key): value for key, value in dict(lines).items()}
    if not lines or not all(map(_text, lines.values())):
        raise ValueError("Hy-MT3 requires non-empty lines.")
    params = {
        "format": POLICY,
        "model": model,
        "languages": [source, target],
        "allowance": allowance,
        "temperature": 0.7,
        "top_p": 0.6,
        "glossary": mt_document.glossary(
            vocab_text, lambda term: _text(term) and len(term.splitlines()) == 1
        ),
        "context": mt_document.context_pairs(context, delivered, _text),
        "lines": lines,
    }
    # Preflight the entire document before any line can incur a charge.
    for line in lines.values():
        call(params, line)
    return params


def with_delivered(params, translations):
    return mt_document.with_delivered(params, translations, _text)


def call(params, line, earlier=()):
    check_pair(*params["languages"])
    pairs = [pair for pair in params["context"] if pair[1]] + list(earlier)
    pairs = pairs[-2:]
    terms = [(term, value) for term, value in params["glossary"] if term in line]
    # UTF-8 bytes conservatively bound ordinary byte-fallback tokens. Leave
    # space for the server's chat template, dropping older examples first.
    limit = min(4096, params["allowance"] if params["allowance"] is not None else 4096)
    while True:
        references = [f"{src} translates to {dst}" for src, dst in pairs + terms]
        prefix = (
            "Reference the following translations:\n" + "\n".join(references) + "\n\n"
            if references
            else ""
        )
        instruction = "must ONLY" if references else "should only"
        prompt = (
            f"{prefix}Translate the following text into Russian. Note that you {instruction} "
            f"output the translated result without any additional explanation:\n\n{line}"
        )
        available = 8192 - 64 - len(prompt.encode("utf-8"))
        # Repricing can change the output allowance without recounting input.
        if available >= 4096 or not pairs:
            break
        pairs.pop(0)
    if min(limit, available) < 1:
        raise ValueError(
            "Hy-MT3 cannot fit this line and its terms in the 8192-token window."
        )
    return {
        "model": params["model"],
        "messages": [{"role": "user", "content": prompt}],
        "temperature": params["temperature"],
        "top_p": params["top_p"],
        "max_tokens": min(limit, available),
    }


def send(params, create):
    return mt_document.send(params, create, call, _text, strict=True)


def sent_text(params):
    return mt_document.sent_text(params, call)
