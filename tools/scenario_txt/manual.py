"""Run from the checkout with python -m tools.scenario_txt.manual."""

import argparse
import json
from pathlib import Path

from .codec import extract, rebuild


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    read = modes.add_parser("extract")
    read.add_argument("original", type=Path)
    read.add_argument("file_id")
    read.add_argument("folder", type=Path)
    read.add_argument("--source", choices=("Japanese", "English"), default="Japanese")
    read.add_argument(
        "--inline-codes",
        action="store_true",
        help="Keep N, V and paired C bracket codes in the local layout",
    )
    write = modes.add_parser("rebuild")
    for field in ("original", "layout", "result", "copy"):
        write.add_argument(field, type=Path)
    args = parser.parse_args()
    try:
        raw = args.original.read_bytes()
        if args.mode == "extract":
            doc, layout = extract(
                raw, args.file_id, source=args.source, inline_codes=args.inline_codes
            )
            args.folder.mkdir()
            for name, value in (("layout.json", layout), ("manual.json", doc)):
                with (args.folder / name).open("x", encoding="utf-8") as out:
                    json.dump(value, out, ensure_ascii=False, indent=2)
        else:
            layout = json.loads(args.layout.read_text(encoding="utf-8-sig"))
            result = json.loads(args.result.read_text(encoding="utf-8-sig"))
            data = rebuild(raw, layout, result)
            with args.copy.open("xb") as out:
                out.write(data)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
