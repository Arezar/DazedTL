"""Prepare a tree of scenario files and rebuild only into a new directory."""

import hashlib
import json
from html import escape
from pathlib import Path

from .codec import extract, rebuild
from .progress import files as track_files


def _outside(root, folder):
    if not root.is_dir() or folder.resolve().is_relative_to(root.resolve()):
        raise ValueError("Choose a source directory and a separate new output folder.")


def _scene(name):
    return "txt_" + hashlib.sha256(name.encode()).hexdigest()[:24]


def _files(root):
    def fail(error):
        raise error

    files = {}
    for parent, dirs, names in root.walk(on_error=fail):
        for name in dirs + names:
            path = parent / name
            if path.is_symlink() or path.is_junction():
                raise ValueError(f"Linked path: {path}")
        for name in names:
            path = parent / name
            if path.suffix.lower() == ".txt":
                if not path.is_file():
                    raise ValueError(f"Not a regular file: {path}")
                files[path.relative_to(root).as_posix()] = path
    if not files:
        raise ValueError("No TXT files found.")
    return dict(sorted(files.items()))


def _preview(raw, layout, rows):
    physical = raw.decode("utf-8-sig").split("\r\n")
    cleaned = {}
    for row in rows:
        cleaned.setdefault(row["id"].split("/part/")[0], []).append(row["source"])

    def pair(number, kind, original, texts):
        return f"<tr><td>{number} · {escape(kind)}</td><td>{escape(original)}</td><td>{'<hr>'.join(map(escape, texts)) or '—'}</td></tr>"

    yield "<table><tr><th>Строка · тип</th><th>Исходник</th><th>В перевод</th></tr>"
    entries = {}
    if "commands" not in layout:
        entries[1] = pair(1, "title", physical[0], [r["source"] for r in rows[:2]])
    for command in layout.get("commands", []):
        index = command["line"]
        entries[index + 1] = pair(
            index + 1,
            command["kind"],
            physical[index],
            [cleaned[field["id"]][0] for field in command["fields"]],
        )
    for block in layout["blocks"]:
        start = block["start"]
        entries[start] = pair(
            start,
            block["kind"],
            "\n".join(physical[start - 1 : block["end"]]),
            cleaned.get(block["id"], []),
        )
    for number in sorted(entries):
        yield entries[number]
    yield "</table>"


def prepare(
    root: Path,
    folder: Path,
    *,
    source="Japanese",
    inline_codes=False,
    report=lambda _v: None,
):
    _outside(root, folder)
    files = _files(root)
    entries = {}
    document = {}
    rows = []
    scenes = set()
    preview = []
    skipped = 0

    def skipped_count():
        return skipped

    for name, path in track_files(files, report, skipped_count):
        raw = path.read_bytes()
        scene = _scene(name)
        if scene in scenes:
            raise ValueError("Duplicate scene ID")
        scenes.add(scene)
        preview.append(f"<h2>{escape(name)}</h2>")
        try:
            doc, layout = extract(raw, scene, source=source, inline_codes=inline_codes)
        except ValueError as error:
            skipped += 1
            reason = str(error).replace(scene, name, 1)
            entries[name] = {"error": reason, "sha256": hashlib.sha256(raw).hexdigest()}
            preview.append(f"<p>Пропущен · {escape(reason)}</p>")
            continue
        entries[name] = {"layout": layout, "count": len(doc["lines"])}
        warnings = [
            f"{name}:{block['start'] + 1}: {block['warning']}"
            for block in layout["blocks"]
            if "warning" in block
        ]
        if warnings:
            entries[name]["warnings"] = warnings
            preview.extend(f"<p>{escape(warning)}</p>" for warning in warnings)
        if not document:
            document = doc
        rows.extend(doc["lines"])
        preview.extend(_preview(raw, layout, doc["lines"]))
    summary = {
        "files": len(files),
        "scenes": len(files) - skipped,
        "lines": len(rows),
        "skipped": skipped,
    }
    folder.mkdir()

    def write(name, value):
        with (folder / name).open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)

    write("layout.json", {"version": 1, "files": entries, "summary": summary})
    if rows:
        write("manual.json", {**document, "lines": rows})
    with (folder / "preview.html").open("x", encoding="utf-8") as stream:
        stream.write("""<!doctype html><html lang="ru"><meta charset="utf-8">
<title>Подготовка TXT</title><style>
body{font:16px/1.5 system-ui;margin:4%;color:#183244}table{width:100%;table-layout:fixed;border-collapse:collapse}
td,th{padding:.7em;border:1px solid #cad6dc;white-space:pre-wrap;overflow-wrap:anywhere;text-align:left}
th{background:#e9f3f3}th:first-child{width:18%}p{color:#983b14}hr{border:1px dashed #cad6dc}
</style><h1>Подготовка TXT</h1>""")
        stream.write(
            f"Файлов {len(files)} · сцен {len(files) - skipped} · строк {len(rows)} · пропущено {skipped}"
        )
        stream.write("\n".join(preview))
    return summary


def restore(
    root: Path, layout, result, folder: Path, *, window=None, report=lambda _v: None
):
    _outside(root, folder)
    output, skipped = assembled(root, layout, result, window=window, report=report)
    folder.mkdir()
    report("Writing TXT")
    for name, data in track_files(output, report, lambda: skipped):
        dest = folder / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(data)


def assembled(root, layout, result, *, window=None, report=lambda _v: None):
    files = _files(root)
    if (
        not isinstance(layout, dict)
        or layout.get("version") != 1
        or not isinstance(layout.get("files"), dict)
        or files.keys() != layout["files"].keys()
    ):
        raise ValueError("Source file list or layout changed")
    if not isinstance(result, dict) or not isinstance(result.get("lines"), list):
        raise ValueError("Expected a Manual export")
    output = {}
    offset = 0
    skipped = sum(
        "error" in item for item in layout["files"].values() if isinstance(item, dict)
    )
    for name, path in track_files(files, report, lambda: skipped):
        entry = layout["files"][name]
        raw = path.read_bytes()
        if not isinstance(entry, dict):
            raise ValueError("Invalid layout entry")
        if "error" in entry:
            if hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
                raise ValueError(f"{name}: skipped file changed")
            output[name] = raw
            continue
        if not isinstance(entry.get("layout"), dict) or entry["layout"].get(
            "file_id"
        ) != _scene(name):
            raise ValueError(f"{name}: scene ID mismatch")
        count = entry.get("count")
        if type(count) is not int or count < 1:
            raise ValueError("Invalid line count")
        part = {**result, "lines": result["lines"][offset : offset + count]}
        output[name] = rebuild(raw, entry.get("layout"), part, window=window)
        offset += count
    if offset != len(result["lines"]):
        raise ValueError("Unexpected extra lines")
    return output, skipped


def verify_copy(root, layout, result, folder):
    expected, skipped = assembled(root, layout, result)
    if folder.is_symlink() or folder.is_junction():
        raise ValueError("Linked restored folder.")
    files = _files(folder)
    if files.keys() != expected.keys() or any(
        files[name].read_bytes() != data for name, data in expected.items()
    ):
        raise ValueError("The restored TXT files changed outside the editor.")
    return skipped
