#!/usr/bin/env python3
"""Sets the version of all three programs in every file that names it. Then add the changes to CHANGELOG.md, commit and tag.

    python3 scripts/version.py 1.4.0
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if len(sys.argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
    sys.exit(__doc__)
NEW = sys.argv[1]
OLD = re.search(r'__version__ = "(.+?)"', (ROOT / "engine/openavatar/__init__.py").read_text(encoding="utf-8"))[1]


def change(name: str, pattern: str, to: str, least: int = 1) -> None:
    f = ROOT / name
    text, n = re.subn(pattern, to, f.read_text(encoding="utf-8"), flags=re.M)
    if n < least:
        sys.exit(f"{name}: version {OLD} is not where it should be")
    f.write_text(text, encoding="utf-8", newline="\n")
    print(f"{name}: {n}")


o = re.escape(OLD)
change("engine/openavatar/__init__.py", f'^__version__ = "{o}"$', f'__version__ = "{NEW}"')
change("engine/pyproject.toml", f'^version = "{o}"$', f'version = "{NEW}"')
for folder in ("ui", "desktop"):
    change(f"{folder}/package.json", rf'^(\s*)"version": "{o}"', rf'\g<1>"version": "{NEW}"')
    f = ROOT / folder / "package-lock.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["version"] = d["packages"][""]["version"] = NEW
    f.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
for f in ("README.md", "scripts/offline_guide.py", *(f"docs/{p.name}" for p in sorted((ROOT / "docs").glob("*.md")))):
    change(f, rf"(OpenAvatar-(?:Studio|Runner|Animator)-|\bv){o}(?=[-\s`]|$)", rf"\g<1>{NEW}", 0)
print(f"{OLD} -> {NEW}")
