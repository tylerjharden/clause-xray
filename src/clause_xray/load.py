from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader


def load_solicitation(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "") for page in reader.pages]
        return "\n".join(pages)
    if suffix in {".txt", ".md", ".text"}:
        return path.read_text(encoding="utf-8")
    raise ValueError(f"unsupported solicitation file: {path.name}")
