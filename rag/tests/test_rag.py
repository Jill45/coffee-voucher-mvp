from pathlib import Path

import pytest

from rag.answer import generate_answer
from rag.core import Chunk, KeywordRetriever, TfidfVectorRetriever, tokenize
from rag.evaluate import load_questions
from rag.scripts.prepare_corpus import chunk_text


def test_tokenize_keeps_sql_identifiers_and_cjk_characters():
    tokens = tokenize("SELECT FOR UPDATE 餘額")

    assert "select" in tokens
    assert "for" in tokens
    assert "update" in tokens
    assert "餘" in tokens
    assert "額" in tokens


def test_chunk_text_uses_overlap_without_losing_tail():
    words = " ".join(f"word{index}" for index in range(10))

    chunks = chunk_text(words, words_per_chunk=6, overlap=2)

    assert chunks[0][1].split()[-2:] == ["word4", "word5"]
    assert chunks[1][1].split()[:2] == ["word4", "word5"]
    assert chunks[-1][1].split()[-1] == "word9"


def sample_chunks():
    return [
        Chunk("lock::0", "lock", "Locking", "chunk-0", "SELECT FOR UPDATE locks rows until transaction end."),
        Chunk("iso::0", "iso", "Isolation", "chunk-0", "READ COMMITTED uses a snapshot for each command."),
        Chunk("app::0", "app", "Application", "chunk-0", "remaining cups are purchased cups minus redemptions."),
    ]


def test_keyword_retrieval_returns_relevant_chunk_first():
    results = KeywordRetriever(sample_chunks()).search("How does SELECT FOR UPDATE lock rows?", top_k=2)

    assert results
    assert results[0].chunk.source_id == "lock"


def test_vector_retrieval_returns_relevant_chunk_first():
    results = TfidfVectorRetriever(sample_chunks()).search("What is READ COMMITTED snapshot behavior?", top_k=2)

    assert results
    assert results[0].chunk.source_id == "iso"


def test_answer_cites_only_retrieved_chunk_ids():
    results = KeywordRetriever(sample_chunks()).search("remaining cups", top_k=1)

    answer = generate_answer("remaining cups", results)

    assert answer.abstained is False
    assert answer.citations == ("app::0",)
    assert "[app::0]" in answer.text


def test_answer_abstains_when_retrieval_has_no_evidence():
    answer = generate_answer("unrelated", [])

    assert answer.abstained is True
    assert answer.citations == ()
    assert "沒有足夠證據" in answer.text


def test_answer_abstains_when_results_match_only_generic_terms():
    results = KeywordRetriever(sample_chunks()).search("production throughput for users", top_k=2)

    answer = generate_answer("production throughput for users", results)

    assert answer.abstained is True
    assert answer.citations == ()


def test_questions_use_manual_source_level_gold_without_exact_corpus_copy():
    questions = load_questions(Path("rag/questions.jsonl"))
    corpus_path = Path("rag/data/corpus.jsonl")
    if not corpus_path.exists():
        pytest.skip("prepared corpus is required for the corpus-copy audit")
    corpus_text = corpus_path.read_text(encoding="utf-8")
    assert len({question["id"] for question in questions}) == 24
    for question in questions:
        assert all("::" not in source_id for source_id in question["gold_source_ids"])
        assert question["question"].lower() not in corpus_text.lower()
