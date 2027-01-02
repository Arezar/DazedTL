"""Conservative Russian name checks shared by the draft and both editors."""

import re
from collections import defaultdict
from dataclasses import dataclass

_NAME = re.compile(r"[А-ЯЁ][а-яё-]*[бвгджзйклмнпрстфхцчшщ]")
_ENDINGS = r"(?:а|у|ом|е|ы|и|ой|ю|я|ем)"
_KANA = r"[ァ-ヿー]"
_WORD = r"[\w‐‑-]"


@dataclass(frozen=True)
class Rule:
    key: str
    name: str
    source: re.Pattern
    exact: re.Pattern
    declined: re.Pattern
    conflict: bool
    spellings: set[str]

    def ambiguous(self, source, before, variants):
        return (
            self.conflict
            or len(self.source.findall(source)) != 1
            or len(variants) != 1
            or self.exact.search(before) is not None
            or any(
                v.casefold() in self.spellings or v.endswith(("ы", "и", "ой"))
                for v in variants
            )
        )


def _rules(review):
    terms = review.get("candidates", [])
    conflicts = {t["source"] for t in review.get("conflicts", [])}
    owners = defaultdict(set)
    genders = defaultdict(set)
    alternatives = defaultdict(set)
    for t in terms:
        owners[t["translation"].casefold()].add(t["source"])
        alternatives[t["source"]].add((t["translation"], t["type"]))
        if t.get("gender") in ("male", "female"):
            genders[t["source"]].add(t["gender"])
        if t.get("conflict") or t.get("gender_conflict"):
            conflicts.add(t["source"])
    spellings = set(owners)
    for t in terms:
        name = t["translation"]
        key = t["source"]
        conflict = (
            key in conflicts
            or len(owners[name.casefold()]) > 1
            or len(genders[key]) > 1
            or len(alternatives[key]) > 1
        )
        if not (
            (t.get("approved") or conflict)
            and t.get("type") == "character"
            and (
                t.get("gender") == "female"
                or (conflict and t.get("gender") == "unknown")
            )
            and _NAME.fullmatch(name)
        ):
            continue
        boundary = _KANA if re.fullmatch(_KANA + "+", key) else _WORD
        source = re.compile(f"(?<!{boundary})" + re.escape(key) + f"(?!{boundary})")
        token = f"(?<!{_WORD})" + re.escape(name)
        exact = re.compile(token + f"(?!{_WORD})")
        declined = re.compile(token + _ENDINGS + f"(?!{_WORD})")
        yield Rule(key, name, source, exact, declined, conflict, spellings)


def inspect(rows, review):
    """Propose only isolated one-to-one replacements, retaining the raw draft."""
    edits = []
    flags = {}
    rules = list(_rules(review))
    for row in rows:
        before = row["translation"]
        fixes = []
        for rule in rules:
            if rule.key not in row["source"] or rule.name not in before:
                continue
            variants = rule.declined.findall(before)
            if not variants:
                continue
            if rule.ambiguous(row["source"], before, variants):
                warning = f"Неоднозначная форма имени · {rule.name}"
                if warning not in flags.setdefault(row["id"], []):
                    flags[row["id"]].append(warning)
            else:
                fixes.append(rule)
        if not fixes or row["id"] in flags:
            continue
        after = before
        for rule in fixes:
            after = rule.declined.sub(rule.name, after)
        edits.append(
            {
                "id": row["id"],
                "source": row["source"],
                "before": before,
                "translation": after,
                "kind": "names",
                "reason": "Восстановлена словарная форма имени · "
                + ", ".join(r.name for r in fixes),
            }
        )
    return edits, flags


def protect(edits, review):
    """Keep approved forms and leave ambiguous corrections for review."""
    for rule in _rules(review):
        for edit in edits:
            if not edit["approved"] or rule.key not in edit["source"]:
                continue
            before, after = edit["before"], edit["translation"]
            old = rule.declined.findall(before)
            new = rule.declined.findall(after)
            if len(rule.exact.findall(before)) > len(rule.exact.findall(after)) and len(
                old
            ) < len(new):
                edit["approved"] = False
                edit["blocked"] = [
                    f"Изменено несклоняемое имя из глоссария · {rule.name}"
                ]
            elif old and old != new and rule.ambiguous(edit["source"], before, old):
                edit["approved"] = False
                edit["blocked"] = [f"Неоднозначная форма имени · {rule.name}"]
