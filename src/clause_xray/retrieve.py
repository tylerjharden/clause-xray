from __future__ import annotations

import math
import re
from collections import Counter

TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


def bm25_top(
    query: str,
    documents: list[tuple[str, str]],
    k: int,
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[str]:
    if k < 1 or not documents:
        return []
    tokenized = [tokenize(text) for _doc_id, text in documents]
    count = len(documents)
    avgdl = sum(len(tokens) for tokens in tokenized) / count
    if avgdl == 0:
        return []
    document_frequency: Counter[str] = Counter()
    for tokens in tokenized:
        document_frequency.update(set(tokens))
    query_terms = tokenize(query)
    scored: list[tuple[float, str]] = []
    for index, tokens in enumerate(tokenized):
        frequency = Counter(tokens)
        length = len(tokens) or 1
        score = 0.0
        for term in query_terms:
            if term not in frequency:
                continue
            df = document_frequency[term]
            idf = math.log(1 + (count - df + 0.5) / (df + 0.5))
            freq = frequency[term]
            denom = freq + k1 * (1 - b + b * length / avgdl)
            score += idf * (freq * (k1 + 1)) / denom
        if score > 0:
            scored.append((score, documents[index][0]))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [doc_id for _score, doc_id in scored[:k]]
