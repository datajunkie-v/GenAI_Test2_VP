"""Local vector store: SQLite for chunks + metadata, a .npy file for the vectors.

Search is hybrid. Dense cosine similarity alone struggles with this corpus
(dozens of near-identical entries like Path.is_file / Path.is_dir, and table
rows where the key is a short code like %j), so I fuse it with BM25 using
reciprocal rank fusion. Identifiers are kept whole by the tokenizer
("os.path.realpath", "%j") and also split into parts, and a chunk whose API
entry is named in the question gets a small boost.
"""

from dataclasses import asdict
from pathlib import Path
import json
import re
import sqlite3

import numpy as np
from rank_bm25 import BM25Okapi

from rag.chunker import Chunk

TOKEN_RE = re.compile(r"%[a-z:]|[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*|\d+(?:\.\d+)*")
IDENT_RE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+|[A-Za-z_]\w*(?=\()")
STRING_RE = re.compile(r"'[^']*'|\"[^\"]*\"")


def tokenize(text: str) -> list[str]:
    tokens = []
    for tok in TOKEN_RE.findall(text.lower()):
        tokens.append(tok)
        if "." in tok and not tok[0].isdigit():
            tokens.extend(tok.split("."))
    return tokens


def identifiers(question: str) -> list[str]:
    """API-looking names in a question, ignoring anything inside string literals."""
    names = IDENT_RE.findall(STRING_RE.sub(" ", question))
    # drop things like "e.g" or "i.e" that only look like dotted names
    return [n for n in names if all(len(part) > 1 for part in n.split("."))]


class Index:
    def __init__(self, index_dir: str):
        path = Path(index_dir)
        if not (path / "index.sqlite").exists():
            raise FileNotFoundError(f"no index in {path}; run `python ingest.py` first")
        self.db_path = path / "index.sqlite"
        con = sqlite3.connect(self.db_path)
        rows = con.execute("SELECT chunk_id, doc, section, entry, anchor, kind, text, versions "
                           "FROM chunks ORDER BY row").fetchall()
        self.documents = [dict(zip(("name", "title", "version", "url", "chunk_count", "ingested_at"), r))
                          for r in con.execute("SELECT name, title, version, url, chunk_count, "
                                               "ingested_at FROM documents")]
        con.close()
        self.chunks = [Chunk(*r[:7], versions=json.loads(r[7])) for r in rows]
        self.by_id = {c.chunk_id: c for c in self.chunks}
        self.vectors = np.load(path / "vectors.npy")
        self.bm25 = BM25Okapi([tokenize(c.text) for c in self.chunks])

    def search(self, query: str, query_vec: np.ndarray, top_k: int, rrf_k: int = 60,
               entry_boost: float = 0.05) -> list[tuple[Chunk, float]]:
        dense = self.vectors @ query_vec
        sparse = self.bm25.get_scores(tokenize(query))
        scores = np.zeros(len(self.chunks))
        for ranking in (np.argsort(-dense), np.argsort(-sparse)):
            for rank, idx in enumerate(ranking):
                scores[idx] += 1.0 / (rrf_k + rank + 1)
        names = [n.lower() for n in identifiers(query)]
        if names:
            for i, c in enumerate(self.chunks):
                if c.entry and any(c.entry.lower().endswith(n) for n in names):
                    scores[i] += entry_boost
        best = np.argsort(-scores)[:top_k]
        return [(self.chunks[i], float(scores[i])) for i in best]


def write_index(index_dir: str, chunks: list[Chunk], vectors: np.ndarray,
                documents: list[dict]) -> None:
    path = Path(index_dir)
    path.mkdir(parents=True, exist_ok=True)
    db = path / "index.sqlite"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE chunks (row INTEGER PRIMARY KEY, chunk_id TEXT UNIQUE, doc TEXT, "
                "section TEXT, entry TEXT, anchor TEXT, kind TEXT, text TEXT, versions TEXT)")
    con.execute("CREATE TABLE documents (name TEXT PRIMARY KEY, title TEXT, version TEXT, "
                "url TEXT, chunk_count INTEGER, ingested_at TEXT)")
    for row, c in enumerate(chunks):
        d = asdict(c)
        con.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?)",
                    (row, d["chunk_id"], d["doc"], d["section"], d["entry"], d["anchor"],
                     d["kind"], d["text"], json.dumps(d["versions"])))
    for doc in documents:
        con.execute("INSERT INTO documents VALUES (?,?,?,?,?,?)",
                    (doc["name"], doc["title"], doc["version"], doc["url"],
                     doc["chunk_count"], doc["ingested_at"]))
    con.commit()
    con.close()
    np.save(path / "vectors.npy", vectors.astype(np.float32))
