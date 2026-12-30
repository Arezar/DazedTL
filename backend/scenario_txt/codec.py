"""Lossless boundaries for the UTF-8 BOM, CRLF scenario dialect."""

import codecs
import hashlib
import re

_EOL = "\r\n"
_TITLE = re.compile(r'\\setgamedatatitle\("([^"\\]+)(?:\\n([^"\\]+))?"\)')
_DIALOG = re.compile(r'\\dlg\("([^"\\]+)"\)')
_CHOICES = re.compile(r'\\sel\("[^"\\]+"(?:,"[^"\\]+")+\)')
_BLOCK = re.compile(r'\\text(?:\("([^"\\]+)"\))?')
_END = r"\endtext"
_RULES = {"encoding": 1, "extraction": 1, "wrapping": 1}
_INLINE_RULES = {**_RULES, "extraction": 2}
_COMMAND_RULES = {**_RULES, "extraction": 3}
_COMMAND_INLINE_RULES = {**_RULES, "extraction": 4}
_MAX_LINES = 3


def _decode(raw):
    if not raw.startswith(codecs.BOM_UTF8):
        raise ValueError("Expected UTF-8 with BOM")
    return raw.decode("utf-8-sig").split(_EOL)


_INLINE = re.compile(r"\\([NVC])\[(0|[1-9][0-9]*)\]")


def _check_line(line, location, inline_codes, color):
    """Validate before joining physical lines so diagnostics keep their location."""
    if not line.strip() or "\\" in (_INLINE.sub("", line) if inline_codes else line):
        raise ValueError(f"{location}: unsupported inline syntax")
    for match in _INLINE.finditer(line):
        if match[1] == "C":
            opening = match[2] != "0"
            if opening == bool(color):
                raise ValueError(f"{location}: invalid color pair")
            color = location if opening else None
    return color


def _fragments(text, key, location):
    """Only the text fragments get IDs. Preserve command order and spacing locally."""
    pieces = []

    def literal(value):
        if not value:
            return
        if "\\" in value:
            raise ValueError(f"{location}: unsupported inline syntax")
        if not any(c.isalnum() for c in value):
            pieces.append(value)
            return
        before = len(value) - len(value.lstrip())
        end = len(value.rstrip())
        pieces.extend(
            [
                value[:before],
                {"id": f"{key}/part/{len(pieces) + 1}", "source": value[before:end]},
                value[end:],
            ]
        )

    start = 0
    for match in _INLINE.finditer(text):
        literal(text[start : match.start()])
        pieces.append(match[0])
        start = match.end()
    literal(text[start:])
    return pieces


def _command(line, location):
    """Return only visible argument spans. Original punctuation stays in place."""
    if title := _TITLE.fullmatch(line):
        kind = "title"
        spans = [title.span(1)]
        if title[2] is not None:
            spans.append(title.span(2))
    elif dialog := _DIALOG.fullmatch(line):
        kind = "dlg"
        spans = [m.span() for m in re.compile(r"[^|]+").finditer(line, *dialog.span(1))]
    elif _CHOICES.fullmatch(line):
        kind = "sel"
        spans = [m.span(1) for m in re.finditer(r'"([^"]+)"', line)]
    else:
        raise ValueError(f"{location}: unknown command or stray text")
    if not spans or any(not line[a:b].strip() for a, b in spans):
        raise ValueError(f"{location}: empty command argument")
    return kind, spans


def extract(
    raw: bytes, file_id: str, *, source="Japanese", inline_codes=False
) -> tuple[dict, dict]:
    """Use a unique, public-safe file ID. Keep the layout local."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", file_id):
        raise ValueError("Expected a short file ID using letters, digits, _ or -")
    if source not in ("Japanese", "English"):
        raise ValueError("Select Japanese or English")
    lines = _decode(raw)
    for i, line in enumerate(lines):
        if any(not c.isprintable() and c != "　" for c in line):
            raise ValueError(f"{file_id}:{i + 1}: unexpected control character")
    rows, blocks, commands = [], [], []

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
                "max_lines": 1 if kind == "ui" else _MAX_LINES,
            }
        )

    i = 0
    while i < len(lines):
        if not lines[i]:
            i += 1
            continue
        header = _BLOCK.fullmatch(lines[i])
        if not header:
            kind, spans = _command(lines[i], f"{file_id}:{i + 1}")
            key = (
                f"{file_id}/title"
                if i == 0 and kind == "title"
                else f"{file_id}/{kind}/{len(commands) + 1}"
            )
            fields = []
            for n, (a, b) in enumerate(spans, 1):
                identity = f"{key}/{n}"
                fields.append({"id": identity, "start": a, "end": b})
                add(identity, lines[i][a:b], "ui")
            commands.append({"line": i, "kind": kind, "fields": fields})
            i += 1
            continue
        if not commands or (header[1] and not header[1].strip()):
            raise ValueError(f"{file_id}:{i + 1}: missing command or invalid speaker")
        speaker = header[1]
        end = i + 1
        color = None
        while end < len(lines) and lines[end] != _END:
            color = _check_line(lines[end], f"{file_id}:{end + 1}", inline_codes, color)
            end += 1
        if color:
            raise ValueError(f"{color}: unclosed color")
        if end == len(lines) or end == i + 1:
            raise ValueError(f"{file_id}:{i + 1}: empty or incomplete block")
        body = lines[i + 1 : end]
        if source == "English":
            text = " ".join(line.strip() for line in body)
        else:
            text = body[0] + "".join(line.removeprefix("　") for line in body[1:])
        left = right = ""
        kind = "narration"
        key = f"{file_id}/block/{len(blocks) + 1:04}"
        if speaker:
            visible = text.rstrip("　 ")
            if not visible or (visible[0] not in "「（" and visible[-1] not in "」）"):
                raise ValueError(f"{file_id}:{i + 2}: unsupported dialogue delimiters")
            if visible[0] + visible[-1] not in ("「」", "（）"):
                blocks.append(
                    {
                        "id": key,
                        "start": i + 1,
                        "end": end + 1,
                        "kind": "unpaired",
                        "speaker": speaker,
                        "skip": True,
                        "warning": "Unmatched dialogue delimiters. Kept original block.",
                    }
                )
                i = end + 1
                continue
            left, right = visible[0], text[len(visible) - 1 :]
            kind = "thought" if left == "（" else "dialogue"
            text = visible[1:-1]
        if not text.strip():
            raise ValueError(f"{file_id}:{i + 2}: empty text")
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
        row_kind = "narration" if kind == "thought" else kind
        if "\\" in text:
            pieces = _fragments(text, key, f"{file_id}:{i + 2}")
            blocks[-1]["pieces"] = pieces
            for piece in pieces:
                if isinstance(piece, dict):
                    add(
                        piece["id"],
                        piece["source"],
                        row_kind,
                        speaker,
                    )
        elif not skip:
            add(key, text, row_kind, speaker)
        i = end + 1
    if not commands:
        raise ValueError(f"{file_id}:1: missing scenario command")
    doc = {
        "format": "dazedtl-translation",
        "version": 1,
        "languages": {"source": source, "target": "Russian"},
        "lines": rows,
    }
    layout = {
        "file_id": file_id,
        "source": source,
        "rules": (_INLINE_RULES if inline_codes else _RULES).copy(),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "blocks": blocks,
    }
    # Keep the original layout for projects prepared with the two-part header.
    if not (
        len(commands) == 1
        and commands[0]["line"] == 0
        and commands[0]["kind"] == "title"
        and len(commands[0]["fields"]) == 2
        and not any("warning" in b or len(b["right"]) > 1 for b in blocks)
    ):
        layout["commands"] = commands
        layout["rules"] = (
            _COMMAND_INLINE_RULES if inline_codes else _COMMAND_RULES
        ).copy()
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
    if expected["kind"] == "ui" and ('"' in value or ("/dlg/" in key and "|" in value)):
        raise ValueError(f"{key}: unsafe command argument")
    return value


def translation_issues(rows, layout):
    """Report editable errors before attempting to rebuild the whole collection."""
    issues = {}
    values = {}
    for row in rows:
        try:
            values[row["id"]] = _replacement(row, row) or row["source"]
        except ValueError as exc:
            issues[row["id"]] = str(exc)
    for entry in layout["files"].values():
        for block in entry.get("layout", {}).get("blocks", []):
            pieces = block.get("pieces", [])
            ids = [piece["id"] for piece in pieces if isinstance(piece, dict)]
            if not ids or not all(key in values for key in ids):
                continue
            total = sum(
                (piece if isinstance(piece, str) else values[piece["id"]]).count("\n")
                for piece in pieces
            )
            if total >= _MAX_LINES:
                for key in ids:
                    issues[key] = f"{block['id']}: check total line count"
    return issues


def rebuild(raw: bytes, layout: dict, result: dict, *, window=None) -> bytes:
    """Re-derive every offset from the original before replacing any text."""
    if not isinstance(layout, dict) or not isinstance(layout.get("file_id"), str):
        raise ValueError("Missing scenario layout")
    doc, actual = extract(
        raw,
        layout["file_id"],
        source=layout.get("source"),
        inline_codes=layout.get("rules") in (_INLINE_RULES, _COMMAND_INLINE_RULES),
    )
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
    missing = {row["id"] for row in result["lines"] if row.get("translation") is None}
    lines = _decode(raw)
    if "commands" in actual:
        for command in actual["commands"]:
            index = command["line"]
            line = lines[index]
            for field in reversed(command["fields"]):
                value = changes[field["id"]]
                if value is not None:
                    line = line[: field["start"]] + value + line[field["end"] :]
            lines[index] = line
    else:
        title = [changes[row["id"]] or row["source"] for row in doc["lines"][:2]]
        lines[0] = r'\setgamedatatitle("' + r"\n".join(title) + '")'
    for block in reversed(actual["blocks"]):
        value = changes.get(block["id"])
        if "pieces" in block:
            pieces = block["pieces"]
            ids = [piece["id"] for piece in pieces if isinstance(piece, dict)]
            if not any(changes[k] is not None for k in ids):
                continue
            if any(k in missing for k in ids):
                raise ValueError(f"{block['id']}: partial translation")
            value = "".join(
                piece
                if isinstance(piece, str)
                else changes[piece["id"]] or piece["source"]
                for piece in pieces
            )
            if value.count("\n") >= _MAX_LINES:
                raise ValueError(f"{block['id']}: check total line count")
        if value is not None:
            if window is not None:
                value = window.wrap(value, block)
            indent = "　" if block["speaker"] else ""
            body = block["left"] + value.replace("\n", _EOL + indent) + block["right"]
            lines[block["start"] : block["end"] - 1] = [body]
    return _EOL.join(lines).encode("utf-8-sig")
