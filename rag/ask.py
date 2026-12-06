"""Ask the local corpus with a selected retrieval baseline."""

from __future__ import annotations

import argparse
from pathlib import Path

from rag.answer import generate_answer
from rag.core import KeywordRetriever, TfidfVectorRetriever, load_corpus


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--retriever", choices=("keyword", "vector"), default="keyword")
    parser.add_argument("--corpus", type=Path, default=ROOT / "rag/data/corpus.jsonl")
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args()
    chunks = load_corpus(args.corpus)
    retriever = KeywordRetriever(chunks) if args.retriever == "keyword" else TfidfVectorRetriever(chunks)
    results = retriever.search(args.question, top_k=args.top_k)
    answer = generate_answer(args.question, results)
    print(answer.text)
    print("\nSources:")
    for result in results:
        source = result.chunk.source_url or result.chunk.source_path or result.chunk.source_id
        print(f"- {result.chunk.chunk_id} score={result.score:.4f} source={source}")


if __name__ == "__main__":
    main()
