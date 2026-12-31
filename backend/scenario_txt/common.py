from dazedtl.translation.results import line_problems, untranslated


def checked_translation(unit, language, text):
    key = unit["id"]
    request = {
        "sources": {key: unit["source"]},
        "constraints": {key: unit["constraints"]},
        "context": {"source_language": language, "target_language": "Russian"},
    }
    problems = line_problems(request, {key: text}, codes=True)
    if problems or untranslated(unit["source"], text, language, "Russian"):
        raise ValueError(f"{key}: {problems.get(key, 'Untranslated')}")
    return text


def glossary(data):
    return (
        "Here are glossary entries with the approved spelling and translation.\n"
        + "\n".join(
            f"# {term['section']}\n{term['source']} ({term['translation']})"
            for term in data["glossary"]
        )
    )
