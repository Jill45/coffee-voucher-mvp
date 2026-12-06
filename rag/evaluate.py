"""Run retrieval and citation-aware generation evaluation."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rag.answer import GeneratedAnswer, generate_answer
from rag.core import Chunk, KeywordRetriever, SearchResult, TfidfVectorRetriever, load_corpus


ROOT = Path(__file__).resolve().parents[1]


class NoRetrieval:
    def search(self, query: str, *, top_k: int = 3) -> list[SearchResult]:
        del query, top_k
        return []


def load_questions(path: Path) -> list[dict[str, Any]]:
    questions = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for question in questions:
        has_gold = bool(question["gold_source_ids"])
        declared_answerable = question["answerability"] == "answerable"
        if has_gold != declared_answerable:
            raise ValueError(f"answerability/gold mismatch for {question['id']}")
    return questions


def _retrieval_metrics(results: list[SearchResult], gold: set[str]) -> tuple[float, float]:
    if not gold:
        return 0.0, 0.0
    retrieved_sources = [result.chunk.source_id for result in results]
    recall = len(set(retrieved_sources) & gold) / len(gold)
    reciprocal_rank = 0.0
    for rank, source_id in enumerate(retrieved_sources, start=1):
        if source_id in gold:
            reciprocal_rank = 1 / rank
            break
    return recall, reciprocal_rank


def _citation_metrics(answer: GeneratedAnswer, chunks_by_id: dict[str, Chunk], gold: set[str]) -> tuple[float, float]:
    cited_sources = {chunks_by_id[citation].source_id for citation in answer.citations}
    if not cited_sources:
        return 0.0, 0.0
    if not gold:
        return 0.0, 0.0
    overlap = cited_sources & gold
    return len(overlap) / len(cited_sources), len(overlap) / len(gold)


def evaluate_retriever(
    name: str,
    retriever: Any,
    questions: list[dict[str, Any]],
    chunks: list[Chunk],
    *,
    top_k: int,
) -> dict[str, Any]:
    chunks_by_id = {chunk.chunk_id: chunk for chunk in chunks}
    recall_values: list[float] = []
    mrr_values: list[float] = []
    citation_precision: list[float] = []
    citation_recall: list[float] = []
    abstention_correct = 0
    records: list[dict[str, Any]] = []

    for question in questions:
        gold = set(question["gold_source_ids"])
        results = retriever.search(question["question"], top_k=top_k)
        answer = generate_answer(question["question"], results)
        recall, mrr = _retrieval_metrics(results, gold)
        precision, citation_recall_value = _citation_metrics(answer, chunks_by_id, gold)
        if gold:
            recall_values.append(recall)
            mrr_values.append(mrr)
            citation_precision.append(precision)
            citation_recall.append(citation_recall_value)
        predicted_abstention = answer.abstained
        abstention_correct += int(predicted_abstention == (not gold))
        records.append(
            {
                "question_id": question["id"],
                "retrieved_chunk_ids": [result.chunk.chunk_id for result in results],
                "retrieved_source_ids": [result.chunk.source_id for result in results],
                "abstained": answer.abstained,
                "citations": list(answer.citations),
                "answer": answer.text,
            }
        )

    return {
        "retriever": name,
        "top_k": top_k,
        "retrieval_recall_at_k": sum(recall_values) / max(len(recall_values), 1),
        "mrr": sum(mrr_values) / max(len(mrr_values), 1),
        "citation_precision": sum(citation_precision) / max(len(citation_precision), 1),
        "citation_recall": sum(citation_recall) / max(len(citation_recall), 1),
        "abstention_accuracy": abstention_correct / max(len(questions), 1),
        "answer_correctness": None,
        "unsupported_claim_rate": None,
        "manual_metrics_note": "Answer correctness and unsupported-claim rate require human claim-level annotation; no values are fabricated.",
        "records": records,
    }


def run(corpus_path: Path, questions_path: Path, output_path: Path, *, top_k: int = 3) -> dict[str, Any]:
    chunks = load_corpus(corpus_path)
    questions = load_questions(questions_path)
    retrievers = {
        "no_retrieval": NoRetrieval(),
        "keyword_bm25": KeywordRetriever(chunks),
        "vector_tfidf": TfidfVectorRetriever(chunks),
    }
    result = {
        "research_topic": "Evidence-grounded RAG for Transaction and Concurrency Explanations",
        "evaluated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "corpus_path": str(corpus_path),
        "question_count": len(questions),
        "answerable_question_count": sum(question["answerability"] == "answerable" for question in questions),
        "evaluation_audit": {
            "ground_truth_unit": "source_id, manually assigned in rag/questions.jsonl",
            "retrieval_recall_at_k": "mean over answerable questions of |retrieved source IDs ∩ gold source IDs| / |gold source IDs|",
            "mrr": "mean over answerable questions of reciprocal rank of the first retrieved chunk whose source ID is gold",
            "citation_precision": "mean over answerable questions of gold cited source IDs / all cited source IDs",
            "citation_recall": "mean over answerable questions of gold cited source IDs / gold source IDs",
            "abstention_accuracy": "mean over all questions of predicted abstention matching the declared answerability label",
            "no_retrieval_baseline": "same 24 questions and generator, with an empty evidence list; it is an abstention negative control, not a free-form answer model",
            "leakage_review": "Questions and gold source IDs are manually authored; no chunk IDs are used as gold labels and no train/test fitting is performed.",
            "post_hoc_tuning_caveat": "The evidence gate was adjusted after an out-of-corpus smoke query; abstention and citation metrics are exploratory, not blind holdout estimates.",
            "manual_metrics": "answer_correctness and unsupported_claim_rate require human claim-level review",
        },
        "config": {
            "top_k": top_k,
            "keyword": {"algorithm": "BM25", "k1": 1.5, "b": 0.75},
            "vector": {"algorithm": "TF-IDF cosine", "embedding_model": None},
            "generation": {"algorithm": "extractive citation-aware composer", "minimum_score": 0.08},
        },
        "systems": [
            evaluate_retriever(name, retriever, questions, chunks, top_k=top_k)
            for name, retriever in retrievers.items()
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=ROOT / "rag/data/corpus.jsonl")
    parser.add_argument("--questions", type=Path, default=ROOT / "rag/questions.jsonl")
    parser.add_argument("--output", type=Path, default=ROOT / "rag/results/evaluation.generated.json")
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args()
    result = run(args.corpus, args.questions, args.output, top_k=args.top_k)
    for system in result["systems"]:
        print(
            f"{system['retriever']}: recall@{args.top_k}={system['retrieval_recall_at_k']:.3f} "
            f"mrr={system['mrr']:.3f} abstention={system['abstention_accuracy']:.3f}"
        )


if __name__ == "__main__":
    main()
