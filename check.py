"""Checks the built site: every internal link works and every episode has a page and audio."""
import json, os, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
OUT, BASE = ROOT / "_site", os.environ.get("BASE_PATH", "").rstrip("/")
bad, seen = [], set()
for f in OUT.rglob("*.html"):
    t = f.read_text("utf-8")
    if t.count("<h1") != 1:
        bad.append(f"{f}: needs exactly one h1")
    for u in re.findall(r'(?:href|src)="(/[^"#?]*)', t):
        if not u.startswith(BASE + "/"):
            bad.append(f"{f}: {u} is outside {BASE}")
        seen.add(u[len(BASE):])
if len(seen) < 10:
    bad.append(f"Only {len(seen)} internal links found. BASE_PATH is probably wrong: {BASE!r}")
for u in seen:
    p = OUT / u.lstrip("/")
    if not (p / "index.html" if u.endswith("/") else p).is_file():
        bad.append(f"Broken link: {u}")
eps = json.loads((ROOT / "data/episodes.json").read_text("utf-8"))
for ep in eps:
    p = OUT / ep["slug"] / "index.html"
    if not p.is_file() or "<audio" not in p.read_text("utf-8") or not ep["audio"].startswith("https://"):
        bad.append("Episode page problem: " + ep["title"])
print("\n".join(bad[:40]) or f"OK: {len(eps)} episodes, {len(seen)} internal addresses")
sys.exit(bool(bad))
