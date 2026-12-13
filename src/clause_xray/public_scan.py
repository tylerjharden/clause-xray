from __future__ import annotations

from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".venv",
    ".audit",
    "node_modules",
    ".next",
    "__pycache__",
    ".pytest_cache",
    "cache",
}
SKIP_FILES = {"public_scan.py"}
BANNED = (
    "Co-Authored-By",
    "Generated with",
    "IP Powerhouse",
    "ip-powerhouse",
    "Cursor Agent",
    "ChatGPT",
)


def scan_tree(root: Path) -> list[str]:
    hits: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name in SKIP_FILES:
            continue
        if path.suffix.lower() not in {".py", ".ts", ".tsx", ".js", ".md", ".json", ".yml", ".yaml", ".txt", ".toml"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for phrase in BANNED:
            if phrase in text:
                hits.append(f"{path.relative_to(root)}: {phrase}")
    return hits
