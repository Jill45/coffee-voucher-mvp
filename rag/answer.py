"""Citation-aware extractive answer generation for the first prototype."""

from __future__ import annotations

from dataclasses import dataclass

from rag.core import SearchResult, tokenize


QUESTION_STOP_WORDS = {
    "a",
    "an",
    "and",
    "at",
    "can",
    "does",
    "for",
    "how",
    "in",
    "is",
    "of",
    "on",
    "one",
    "the",
    "to",
    "what",
    "when",
    "which",
    "why",
}


@dataclass(frozen=True)
class GeneratedAnswer:
    text: str
    citations: tuple[str, ...]
    abstained: bool


def _excerpt(text: str, limit: int = 360) -> str:
    normalized = " ".join(text.split())
    if len(normalized) <= limit:
        return normalized
    shortened = normalized[:limit].rsplit(" ", 1)[0]
    return f"{shortened}…"


def generate_answer(
    question: str,
    results: list[SearchResult],
    *,
    minimum_score: float = 0.08,
    max_citations: int = 2,
    minimum_query_term_coverage: float = 0.35,
    minimum_distinct_query_terms: int = 2,
) -> GeneratedAnswer:
    """Return only excerpts from retrieved chunks and their real chunk IDs.

    This deliberately avoids an external LLM. It is an auditable generation
    baseline: unsupported prose is not invented, and low-confidence retrieval
    produces an explicit abstention.
    """

    usable = [result for result in results if result.score >= minimum_score][:max_citations]
    query_terms = set(tokenize(question)) - QUESTION_STOP_WORDS
    evidence_terms = set(tokenize(" ".join(result.chunk.text for result in usable)))
    matched_terms = query_terms & evidence_terms
    query_coverage = len(matched_terms) / max(len(query_terms), 1)
    if not usable:
        return GeneratedAnswer(
            text="目前 corpus 沒有足夠證據回答此問題。",
            citations=(),
            abstained=True,
        )
    if (
        len(matched_terms) < minimum_distinct_query_terms
        or query_coverage < minimum_query_term_coverage
    ):
        return GeneratedAnswer(
            text="目前 corpus 沒有足夠證據回答此問題。",
            citations=(),
            abstained=True,
        )

    lines = ["根據目前 corpus 可直接追溯的證據："]
    for result in usable:
        lines.append(f"- {_excerpt(result.chunk.text)} [{result.chunk.chunk_id}]")
    return GeneratedAnswer("\n".join(lines), tuple(result.chunk.chunk_id for result in usable), False)
