"""Fail the build if user-facing text implies terrain or conditions are safe.

Safety principle 2 (docs/SAFETY.md): no "safe" or "go" outputs. The product describes terrain;
it never green-lights it. This scans UI source and copy for forbidden wording.

A line may opt out with the marker ``safety-lint: allow`` and a reason, for the rare text that
*negates* the claim, e.g. the disclaimer "This tool never tells you terrain is safe."
Every allowed line is printed so reviewers see each exception.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

# Directories holding user-facing text. Docs and tests are excluded: they discuss the rule itself.
UI_DIRS = ("web", "mobile", "api/src")
UI_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".json", ".md", ".mdx", ".html", ".py", ".txt"}
SKIP_PARTS = {"node_modules", ".next", "dist", "build", "__pycache__", "tests", "__tests__"}
ALLOW_MARKER = "safety-lint: allow"

FORBIDDEN: list[tuple[str, re.Pattern[str]]] = [
    ("safe-word", re.compile(r"\b(un)?saf(e|er|est|ely|ety\s+score)\b", re.I)),
    ("go/no-go", re.compile(r"\bno[\s-]?go\b|\bgo\s*/\s*no[\s-]?go\b", re.I)),
    ("green-light", re.compile(r"\bgreen[\s-]?light", re.I)),
    ("good-to-go", re.compile(r"\b(good|ok|okay|clear(ed)?)\s+to\s+(go|ski|ride|descend)\b", re.I)),
    ("all-clear", re.compile(r"\ball[\s-]clear\b", re.I)),
    ("risk-free", re.compile(r"\b(risk|hazard)[\s-]free\b|\bno\s+(avalanche\s+)?risk\b", re.I)),
    (
        "go-terrain",
        re.compile(r"\bgo\b[^.\n]{0,25}\b(route|slope|terrain|line|tour|zone)\b", re.I),
    ),
    (
        "recommend-route",
        re.compile(r"\brecommended\s+(route|line|slope|descent)\b", re.I),
    ),
]


@dataclass(frozen=True)
class Finding:
    path: Path
    line_no: int
    rule: str
    text: str


def scan_text(path: Path, text: str) -> tuple[list[Finding], list[Finding]]:
    """Return (violations, allowed exceptions) for one file's text."""
    bad: list[Finding] = []
    allowed: list[Finding] = []
    for i, line in enumerate(text.splitlines(), 1):
        for rule, pat in FORBIDDEN:
            if pat.search(line):
                f = Finding(path, i, rule, line.strip())
                (allowed if ALLOW_MARKER in line else bad).append(f)
    return bad, allowed


def iter_ui_files(root: Path, dirs: Iterable[str] = UI_DIRS) -> Iterator[Path]:
    for d in dirs:
        base = root / d
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix in UI_SUFFIXES and not SKIP_PARTS & set(p.parts):
                yield p


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[0]) if argv else Path(__file__).resolve().parents[1]
    violations: list[Finding] = []
    for p in iter_ui_files(root):
        bad, allowed = scan_text(p, p.read_text(encoding="utf-8", errors="replace"))
        violations += bad
        for f in allowed:
            print(f"allowed  {f.path.relative_to(root)}:{f.line_no} [{f.rule}] {f.text}")
    for f in violations:
        print(f"FORBIDDEN {f.path.relative_to(root)}:{f.line_no} [{f.rule}] {f.text}")
    if violations:
        print(f"\n{len(violations)} forbidden phrase(s). See docs/SAFETY.md, principle 2.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
