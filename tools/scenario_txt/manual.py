"""Run from the checkout with python -m tools.scenario_txt.manual."""

import argparse
import json
from pathlib import Path

from .codec import extract, rebuild
from .collection import prepare, restore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("extract", "prepare"):
        read = modes.add_parser(mode)
        read.add_argument("original", type=Path)
        if mode == "extract":
            read.add_argument("file_id")
        read.add_argument("folder", type=Path)
        read.add_argument(
            "--source", choices=("Japanese", "English"), default="Japanese"
        )
        read.add_argument(
            "--inline-codes",
            action="store_true",
            help="Keep N, V and paired C bracket codes in the local layout",
        )
    for mode in ("rebuild", "restore"):
        write = modes.add_parser(mode)
        for field in ("original", "layout", "result", "copy"):
            write.add_argument(field, type=Path)
        write.add_argument("--font", type=Path)
        for option in ("size", "width", "height", "line-height"):
            write.add_argument("--" + option, type=int)
        write.add_argument("--substitutions", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "prepare":
            summary = prepare(
                args.original,
                args.folder,
                source=args.source,
                inline_codes=args.inline_codes,
            )
            print(json.dumps(summary))
            if not summary["lines"]:
                parser.error("No valid scenes. Check preview.html")
            return
        if args.mode == "extract":
            doc, layout = extract(
                args.original.read_bytes(),
                args.file_id,
                source=args.source,
                inline_codes=args.inline_codes,
            )
            args.folder.mkdir()
            for name, value in (("layout.json", layout), ("manual.json", doc)):
                with (args.folder / name).open("x", encoding="utf-8") as out:
                    json.dump(value, out, ensure_ascii=False, indent=2)
        else:
            layout = json.loads(args.layout.read_text(encoding="utf-8-sig"))
            result = json.loads(args.result.read_text(encoding="utf-8-sig"))
            window = None
            if any(
                v is not None
                for v in (
                    args.font,
                    args.size,
                    args.width,
                    args.height,
                    args.line_height,
                    args.substitutions,
                )
            ):
                from backend.scenario_txt.wrapping import Window

                values = (
                    json.loads(args.substitutions.read_text(encoding="utf-8-sig"))
                    if args.substitutions
                    else {}
                )
                window = Window.from_font(
                    args.font,
                    args.size,
                    args.width,
                    args.height,
                    args.line_height,
                    values,
                )
            if args.mode == "restore":
                restore(args.original, layout, result, args.copy, window=window)
                return
            data = rebuild(args.original.read_bytes(), layout, result, window=window)
            with args.copy.open("xb") as out:
                out.write(data)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
