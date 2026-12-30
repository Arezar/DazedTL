"""Opt-in VNDB Kana character metadata. No script data leaves the PC."""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx

API = "https://api.vndb.org/kana/character"


def fetch(client, novel):
    found = re.fullmatch(
        r"(?:https://vndb\.org/)?(v[1-9][0-9]*)(?:/chars)?/?(?:#chars)?", novel
    )
    if not found:
        raise ValueError("Expected VNDB vID or VNDB character page")
    vid = found[1]
    cards = []
    for page in range(1, 101):
        response = client.post(
            API,
            json={
                "filters": ["vn", "=", ["id", "=", vid]],
                "fields": "name,original,sex,vns.id,vns.role,vns.spoiler",
                "results": 100,
                "page": page,
            },
            follow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        for item in data["results"]:
            link = next(
                (v for v in item["vns"] if v["id"] == vid and v["spoiler"] == 0), None
            )
            if link:
                sex = (item.get("sex") or [None])[0]
                cards.append(
                    {
                        "id": item["id"],
                        "original": item["original"],
                        "name": item["name"],
                        "role": link["role"],
                        "gender": {"m": "male", "f": "female"}.get(sex, "unknown"),
                    }
                )
        if not data["more"]:
            return {
                "version": 1,
                "vn": vid,
                "source": f"https://vndb.org/{vid}/chars",
                "date": datetime.now(UTC).isoformat(),
                "characters": cards,
            }
    raise ValueError("Too many VNDB pages")


def match(cards, speakers):
    result = {}
    for speaker in set(speakers) - {None, ""}:
        hits = [c for c in cards if speaker in (c["original"], c["name"])]
        if len(hits) == 1:
            result[speaker] = hits[0]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("novel")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with httpx.Client(timeout=40, trust_env=False) as client:
        data = fetch(client, args.novel)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
    print(len(data["characters"]))


if __name__ == "__main__":
    main()
