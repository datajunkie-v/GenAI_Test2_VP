"""Builds the local index: parse the .rst docs, chunk them, embed, save.

Usage:  python ingest.py [--config config.yaml]
Run once before starting the API. It reads only local files; the embedding
model is served by the local Ollama instance.
"""

from datetime import datetime, timezone
from pathlib import Path
import argparse
import time

from rag.chunker import chunk_rst
from rag.config import load_config
from rag.models import make_embedder
from rag.store import write_index


def build_chunks(cfg: dict):
    chunks, documents = [], []
    for doc in cfg["corpus"]["documents"]:
        raw = (Path(cfg["corpus"]["docs_dir"]) / doc["file"]).read_text(encoding="utf-8")
        doc_chunks = chunk_rst(doc["file"], raw, cfg["chunking"]["max_chars"],
                               cfg["chunking"]["table_rows_per_chunk"])
        chunks += doc_chunks
        documents.append({"name": doc["file"], "title": doc["title"], "version": doc["version"],
                          "url": doc["url"], "chunk_count": len(doc_chunks)})
    return chunks, documents


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default=None)
    args = parser.parse_args()
    cfg = load_config(args.config)

    started = time.perf_counter()
    chunks, documents = build_chunks(cfg)
    for d in documents:
        print(f"{d['name']:<14} {d['chunk_count']:>4} chunks")

    embedder = make_embedder(cfg)
    vectors = embedder.embed([c.text for c in chunks])
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for d in documents:
        d["ingested_at"] = stamp
    write_index(cfg["corpus"]["index_dir"], chunks, vectors, documents)
    print(f"indexed {len(chunks)} chunks ({vectors.shape[1]}-dim) in "
          f"{time.perf_counter() - started:.1f}s -> {cfg['corpus']['index_dir']}")


if __name__ == "__main__":
    main()
