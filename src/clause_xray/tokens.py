from __future__ import annotations

import tiktoken

ENCODINGS = ("o200k_base", "cl100k_base")


def count_tokens(text: str, encoding: str = "o200k_base") -> int:
    if encoding not in ENCODINGS:
        raise ValueError(f"unsupported encoding: {encoding}")
    return len(tiktoken.get_encoding(encoding).encode(text))
