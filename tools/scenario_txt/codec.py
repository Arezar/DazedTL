"""Lossless boundaries for the UTF-8 BOM, CRLF scenario dialect."""

import codecs
import hashlib
import re

_EOL = "\r\n"
_TITLE = re.compile(r'\\setgamedatatitle\("([^"\\]+)\\n([^"\\]+)"\)')
_BLOCK = re.compile(r'\\text(?:\("([^"\\]+)"\))?')
_END = r"\endtext"
_RULES = {"encoding": 1, "extraction": 1, "wrapping": 1}


def _decode(raw):
    if not raw.startswith(codecs.BOM_UTF8):
        raise ValueError("Expected UTF-8 with BOM")
    return raw.decode("utf-8-sig").split(_EOL)


def extract(raw: bytes, file_id: str, *, source="Japanese") -> tuple[dict, dict]:
    """Use a unique, public-safe file ID. Keep the layout local."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", file_id):
        raise ValueError("Expected a short file ID using letters, digits, _ or -")
    if source not in ("Japanese", "English"):
        raise ValueError("Select Japanese or English")
    lines = _decode(raw)
    for i, line in enumerate(lines):
        if any(not c.isprintable() and c != "　" for c in line):
            raise ValueError(f"{file_id}:{i + 1}: unexpected control character")
    title = _TITLE.fullmatch(lines[0])
    if not title or not all(part.strip() for part in title.groups()):
        raise ValueError(f"{file_id}:1: unsupported title")
    rows, blocks = [], []

    def add(key, text, kind, speaker=None):
        rows.append(
            {
                "id": key,
                "scene": file_id,
                "group": file_id,
                "kind": kind,
                "source": text,
                "speaker": speaker,
                "translation": None,
                "max_lines": 1 if kind == "ui" else 3,
            }
        )

    for n, part in enumerate(title.groups(), 1):
        add(f"{file_id}/title/{n}", part, "ui")
    i = 1
    while i < len(lines):
        if not lines[i]:
            i += 1
            continue
        header = _BLOCK.fullmatch(lines[i])
        if not header or (header[1] and not header[1].strip()):
            raise ValueError(f"{file_id}:{i + 1}: unknown command or stray text")
        speaker = header[1]
        end = i + 1
        while end < len(lines) and lines[end] != _END:
            if not lines[end].strip() or "\\" in lines[end]:
                raise ValueError(f"{file_id}:{end + 1}: unsupported inline syntax")
            end += 1
        if end == len(lines) or end == i + 1:
            raise ValueError(f"{file_id}:{i + 1}: empty or incomplete block")
        body = lines[i + 1 : end]
        if source == "English":
            text = " ".join(line.strip() for line in body)
        else:
            text = body[0] + "".join(line.removeprefix("　") for line in body[1:])
        left = right = ""
        kind = "narration"
        if speaker:
            left, right = text[0], text[-1]
            if left + right not in ("「」", "（）"):
                raise ValueError(f"{file_id}:{i + 2}: unsupported dialogue delimiters")
            kind = "thought" if left == "（" else "dialogue"
            text = text[1:-1]
        if not text.strip():
            raise ValueError(f"{file_id}:{i + 2}: empty text")
        key = f"{file_id}/block/{len(blocks) + 1:04}"
        skip = bool(re.fullmatch(r"[…。！？、.!?　 ]+", text))
        blocks.append(
            {
                "id": key,
                "start": i + 1,
                "end": end + 1,
                "speaker": speaker,
                "left": left,
                "right": right,
                "kind": kind,
                "skip": skip,
            }
        )
        if not skip:
            add(key, text, "narration" if kind == "thought" else kind, speaker)
        i = end + 1
    doc = {
        "format": "dazedtl-translation",
        "version": 1,
        "languages": {"source": source, "target": "Russian"},
        "lines": rows,
    }
    layout = {
        "file_id": file_id,
        "source": source,
        "rules": _RULES.copy(),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "blocks": blocks,
    }
    return doc, layout


def _replacement(expected, row):
    key = expected["id"]
    if not isinstance(row, dict) or any(
        row.get(k) != expected[k] for k in ("id", "source")
    ):
        raise ValueError(f"{key}: wrong line order, ID or source")
    value = row.get("translation")
    if value is None or value == expected["source"]:
        return None
    if not isinstance(value, str) or any(c in value for c in "\\「」（）"):
        raise ValueError(f"{key}: unsupported translation or command")
    parts = value.split("\n")
    if len(parts) > expected["max_lines"] or any(
        not part.strip() or any(not c.isprintable() and c != "　" for c in part)
        for part in parts
    ):
        raise ValueError(f"{key}: check line count, controls and blank lines")
    if expected["kind"] == "ui" and '"' in value:
        raise ValueError(f"{key}: unsafe title")
    return value


def rebuild(raw: bytes, layout: dict, result: dict) -> bytes:
    """Re-derive every offset from the original before replacing any text."""
    if not isinstance(layout, dict) or not isinstance(layout.get("file_id"), str):
        raise ValueError("Missing scenario layout")
    doc, actual = extract(raw, layout["file_id"], source=layout.get("source"))
    if actual != layout:
        raise ValueError("Original or layout has changed")
    if (
        not isinstance(result, dict)
        or any(result.get(k) != doc[k] for k in ("format", "version", "languages"))
        or not isinstance(result.get("lines"), list)
        or len(result["lines"]) != len(doc["lines"])
    ):
        raise ValueError("Wrong document, languages or line count")
    changes = {
        expected["id"]: _replacement(expected, row)
        for expected, row in zip(doc["lines"], result["lines"], strict=True)
    }
    lines = _decode(raw)
    title = [changes[row["id"]] or row["source"] for row in doc["lines"][:2]]
    lines[0] = r'\setgamedatatitle("' + r"\n".join(title) + '")'
    for block in reversed(actual["blocks"]):
        value = changes.get(block["id"])
        if value is not None:
            indent = "　" if block["speaker"] else ""
            body = block["left"] + value.replace("\n", _EOL + indent) + block["right"]
            lines[block["start"] : block["end"] - 1] = [body]
    return _EOL.join(lines).encode("utf-8-sig")
