"""Dependency-light retrieval primitives used by the prototype."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


def tokenize(text: str) -> list[str]:
    """Tokenize English identifiers and individual CJK characters."""

    return [token.lower() for token in TOKEN_PATTERN.findall(text)]


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    source_id: str
    title: str
    locator: str
    text: str
    source_url: str | None = None
    source_path: str | None = None


@dataclass(frozen=True)
class SearchResult:
    chunk: Chunk
    score: float


def load_corpus(path: str | Path) -> list[Chunk]:
    import json

    chunks: list[Chunk] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        chunks.append(Chunk(**payload))
    return chunks


class KeywordRetriever:
    """BM25 keyword baseline with no external search dependency."""

    def __init__(self, chunks: Iterable[Chunk], *, k1: float = 1.5, b: float = 0.75):
        self.chunks = list(chunks)
        self.k1 = k1
        self.b = b
        self.tokens = [tokenize(chunk.text) for chunk in self.chunks]
        self.lengths = [len(tokens) for tokens in self.tokens]
        self.average_length = sum(self.lengths) / max(len(self.lengths), 1)
        self.document_frequency: Counter[str] = Counter()
        for tokens in self.tokens:
            self.document_frequency.update(set(tokens))

    def search(self, query: str, *, top_k: int = 3) -> list[SearchResult]:
        query_terms = tokenize(query)
        if not query_terms:
            return []
        document_count = len(self.chunks)
        results: list[SearchResult] = []
        for index, terms in enumerate(self.tokens):
            term_counts = Counter(terms)
            score = 0.0
            for term in query_terms:
                frequency = term_counts.get(term, 0)
                if not frequency:
                    continue
                document_frequency = self.document_frequency[term]
                idf = math.log(1 + (document_count - document_frequency + 0.5) / (document_frequency + 0.5))
                denominator = frequency + self.k1 * (
                    1 - self.b + self.b * self.lengths[index] / max(self.average_length, 1)
                )
                score += idf * frequency * (self.k1 + 1) / denominator
            if score > 0:
                results.append(SearchResult(self.chunks[index], score))
        return sorted(results, key=lambda result: (-result.score, result.chunk.chunk_id))[:top_k]


class TfidfVectorRetriever:
    """TF-IDF cosine retrieval; a transparent vector baseline without model downloads."""

    def __init__(self, chunks: Iterable[Chunk]):
        self.chunks = list(chunks)
        self.tokens = [tokenize(chunk.text) for chunk in self.chunks]
        document_frequency: Counter[str] = Counter()
        for tokens in self.tokens:
            document_frequency.update(set(tokens))
        document_count = len(self.chunks)
        self.idf = {
            term: math.log((document_count + 1) / (frequency + 1)) + 1
            for term, frequency in document_frequency.items()
        }
        self.vectors = [self._vectorize(tokens) for tokens in self.tokens]

    def _vectorize(self, tokens: list[str]) -> dict[str, float]:
        counts = Counter(tokens)
        total = max(len(tokens), 1)
        return {
            term: (count / total) * self.idf.get(term, 1.0)
            for term, count in counts.items()
        }

    @staticmethod
    def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
        if not left or not right:
            return 0.0
        dot = sum(value * right.get(term, 0.0) for term, value in left.items())
        left_norm = math.sqrt(sum(value * value for value in left.values()))
        right_norm = math.sqrt(sum(value * value for value in right.values()))
        if left_norm == 0 or right_norm == 0:
            return 0.0
        return dot / (left_norm * right_norm)

    def search(self, query: str, *, top_k: int = 3) -> list[SearchResult]:
        query_vector = self._vectorize(tokenize(query))
        results = [
            SearchResult(chunk, self._cosine(query_vector, vector))
            for chunk, vector in zip(self.chunks, self.vectors)
        ]
        return [
            result
            for result in sorted(results, key=lambda result: (-result.score, result.chunk.chunk_id))[:top_k]
            if result.score > 0
        ]
