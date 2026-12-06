"""Fetch the configured corpus and build reproducible local chunks.

Downloaded source text is intentionally generated under rag/data and ignored
by Git. The repository stores the source manifest and this preparation code,
not a mirror of PostgreSQL's documentation.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]


class ParagraphParser(HTMLParser):
    """Keep headings and prose while discarding page navigation markup."""

    BLOCK_TAGS = {"h1", "h2", "h3", "h4", "p", "li"}

    def __init__(self) -> None:
        super().__init__()
        self.current_tag: str | None = None
        self.current: list[str] = []
        self.blocks: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag in self.BLOCK_TAGS and self.current_tag is None:
            self.current_tag = tag
            self.current = []

    def handle_data(self, data: str) -> None:
        if self.current_tag is not None:
            self.current.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != self.current_tag:
            return
        text = re.sub(r"\s+", " ", "".join(self.current)).strip()
        if text:
            self.blocks.append((tag, text))
        self.current_tag = None
        self.current = []


def fetch_url(url: str, raw_path: Path | None = None) -> tuple[str, str, str]:
    if raw_path is not None and raw_path.exists():
        return url, raw_path.read_text(encoding="utf-8", errors="replace"), "cached_raw"
    request = Request(url, headers={"User-Agent": "CoffeeVoucher-RAG-Research/0.1"})
    with urlopen(request, timeout=30) as response:
        final_url = response.geturl()
        body = response.read().decode(response.headers.get_content_charset() or "utf-8", errors="replace")
    return final_url, body, "https"


def parse_html(html: str) -> str:
    parser = ParagraphParser()
    parser.feed(html)
    lines: list[str] = []
    for tag, text in parser.blocks:
        prefix = "#" if tag.startswith("h") else ""
        lines.append(f"{prefix} {text}".strip())
    return "\n\n".join(lines)


def normalize_local_text(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def chunk_text(text: str, *, words_per_chunk: int = 180, overlap: int = 35) -> list[tuple[int, str]]:
    words = text.split()
    if not words:
        return []
    step = max(words_per_chunk - overlap, 1)
    chunks: list[tuple[int, str]] = []
    for start in range(0, len(words), step):
        content = " ".join(words[start : start + words_per_chunk]).strip()
        if content:
            chunks.append((start, content))
        if start + words_per_chunk >= len(words):
            break
    return chunks


def prepare(
    manifest_path: Path,
    output_path: Path,
    metadata_path: Path,
    raw_dir: Path | None = None,
) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    retrieved_at = datetime.now(UTC).replace(microsecond=0).isoformat()
    chunks: list[dict[str, object]] = []
    prepared_sources: list[dict[str, object]] = []

    for source in manifest["sources"]:
        source = dict(source)
        if source["kind"] == "postgresql_official":
            raw_path = raw_dir / f"{source['source_id']}.html" if raw_dir is not None else None
            final_url, html, retrieval_mode = fetch_url(str(source["url"]), raw_path)
            text = parse_html(html)
            source["resolved_url"] = final_url
            source["retrieval_mode"] = retrieval_mode
        else:
            path = ROOT / str(source["path"])
            text = normalize_local_text(path.read_text(encoding="utf-8"))
        source["retrieved_at"] = retrieved_at
        source["character_count"] = len(text)
        source["chunk_count"] = 0
        prepared_sources.append(source)

        for index, (_, content) in enumerate(chunk_text(text)):
            chunk_id = f"{source['source_id']}::chunk-{index:04d}"
            chunks.append(
                {
                    "chunk_id": chunk_id,
                    "source_id": source["source_id"],
                    "title": source["title"],
                    "locator": f"chunk-{index:04d}",
                    "text": content,
                    "source_url": source.get("resolved_url") or source.get("url"),
                    "source_path": source.get("path"),
                }
            )
            source["chunk_count"] = int(source["chunk_count"]) + 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        "".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in chunks),
        encoding="utf-8",
    )
    metadata = {
        "research_topic": manifest["research_topic"],
        "prepared_at": retrieved_at,
        "chunking": {"words_per_chunk": 180, "overlap_words": 35},
        "sources": prepared_sources,
        "chunk_count": len(chunks),
    }
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "rag/corpus/sources.json")
    parser.add_argument("--output", type=Path, default=ROOT / "rag/data/corpus.jsonl")
    parser.add_argument("--metadata", type=Path, default=ROOT / "rag/data/manifest.json")
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=ROOT / "rag/data/raw",
        help="Optional ignored directory containing cached source_id.html files.",
    )
    args = parser.parse_args()
    try:
        metadata = prepare(args.manifest, args.output, args.metadata, args.raw_dir)
    except Exception as error:  # pragma: no cover - CLI error presentation
        print(f"corpus preparation failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
    print(json.dumps({"prepared_at": metadata["prepared_at"], "chunk_count": metadata["chunk_count"]}))


if __name__ == "__main__":
    main()
