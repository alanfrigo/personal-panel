"""Language of the dashboard.

Source texts are in English and go through T(). Other languages live in locales/<language>.json, keyed by the
English text. Collectors store plain English, which L() translates when it is shown.
"""
import functools
import json
import os
import re
import tomllib
from pathlib import Path

CONF = Path(os.environ.get("PANEL_CONFIG") or Path.home() / ".config/personal-panel")
LOCALES = Path(__file__).resolve().parent.parent / "locales"
LANGUAGES = ("en", *sorted(p.stem for p in LOCALES.glob("*.json")))


def match(code):
    """'pt', 'pt_BR.UTF-8' or 'PT-br' -> 'pt-BR'. None when there is no such language."""
    c = (code or "").split(".")[0].replace("_", "-").lower()
    return next((x for x in LANGUAGES if x.lower() == c), None) or next((x for x in LANGUAGES if x.split("-")[0].lower() == c.split("-")[0]), None)


def _chosen():
    try:
        with open(CONF / "config.toml", "rb") as f:
            return match(tomllib.load(f).get("language"))
    except (OSError, ValueError):
        return None


LANG = match(os.environ.get("PANEL_LANG")) or _chosen() or "en"
TEXTS = json.loads((LOCALES / f"{LANG}.json").read_text()) if LANG != "en" else {}


def T(text, *args):
    """The text in the chosen language, with the {} filled in. A '#2' at the end tells apart equal texts with different translations."""
    text = TEXTS.get(text) or (text[:-2] if text[-2:-1] == "#" and text[-1].isdigit() else text)
    return text.format(*args) if args else text


@functools.lru_cache(2048)
def L(value):
    """Translates a value that was stored in English: whole, with its numbers taken out, or piece by piece."""
    if LANG == "en" or not value:
        return value
    if value in TEXTS:
        return TEXTS[value]
    bare = re.sub(r"\d+", "{}", value)
    if bare in TEXTS:
        return TEXTS[bare].format(*re.findall(r"\d+", value))
    for sep, joined in ((", ", ", "), (" and ", f" {T('and')} ")):
        if sep in value:
            return joined.join(L(x) if L(x) != x else L(x.capitalize()).lower() if L(x.capitalize()) != x.capitalize() else x for x in value.split(sep))
    return value
