import pytest

from ingest import build_chunks
from rag.config import load_config
from rag.store import Index, write_index
from tests.fakes import HashEmbedder


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def index(cfg, tmp_path_factory):
    """A real index over the real corpus, embedded with the hashing fake."""
    chunks, documents = build_chunks(cfg)
    for d in documents:
        d["ingested_at"] = "2026-01-01T00:00:00+00:00"
    path = tmp_path_factory.mktemp("index")
    write_index(str(path), chunks, HashEmbedder().embed([c.text for c in chunks]), documents)
    return Index(str(path))
