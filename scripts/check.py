#!/usr/bin/env -S python3 -I
"""Checks that need no services: Python and TOML syntax, and that every text has a translation with the same {} as the original."""
import ast
import json
import re
import sys
import tomllib
from pathlib import Path

R = Path(__file__).resolve().parent.parent
bad, texts = [], set()
for p in [*(R / "collector").glob("*.py"), *(R / "scripts").glob("*.py")]:
    for x in ast.walk(ast.parse(p.read_text(), str(p))):
        if isinstance(x, ast.Call) and getattr(x.func, "id", "") == "T" and x.args and isinstance(x.args[0], ast.Constant):
            texts.add(x.args[0].value)
for p in (R / "config").glob("*.toml"):
    tomllib.loads(p.read_text())
holes = lambda t: len(re.findall(r"\{[^}]*\}", t))
for p in (R / "locales").glob("*.json"):
    cat = json.loads(p.read_text())
    bad += [f"{p.name}: missing {t!r}" for t in sorted(texts - cat.keys())]
    bad += [f"{p.name}: different number of {{}} in {k!r}" for k, v in cat.items() if holes(k) != holes(v)]
js = (R / "web/panel.js").read_text()
known = set(re.findall(r'^    "((?:[^"\\]|\\.)*)": "', js, re.M))
bad += [f"panel.js: missing {t!r}" for t in sorted(set(re.findall(r"\bT\('((?:[^'\\]|\\.)*)'", js)) - known)]
print("\n".join(bad) or f"{len(texts)} texts, all translated.")
sys.exit(bool(bad))
