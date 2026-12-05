"""API behaviour: validation, status codes, refusals and timeouts."""

import copy
import time

from fastapi.testclient import TestClient

from rag.api import create_app
from rag.models import ModelUnavailable
from tests.fakes import HashEmbedder, ScriptedLLM


def client_for(cfg, index, llm=None, **overrides):
    cfg = copy.deepcopy(cfg)
    cfg["corpus"]["index_dir"] = str(index.db_path.parent)
    for key, value in overrides.items():
        cfg["api"][key] = value
    app = create_app(cfg, llm or ScriptedLLM(), HashEmbedder(), check_models=False)
    return TestClient(app)


def test_documents_lists_the_corpus(cfg, index):
    with client_for(cfg, index) as client:
        r = client.get("/documents")
    assert r.status_code == 200
    names = {d["name"] for d in r.json()["documents"]}
    assert names == {"datetime.rst", "time.rst", "pathlib.rst", "os.path.rst"}
    assert all(d["chunk_count"] > 0 and d["ingested_at"] for d in r.json()["documents"])


def test_query_returns_result_fields(cfg, index):
    with client_for(cfg, index) as client:
        r = client.post("/query", json={"question": "What does Path.write_text do?"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"request_id", "answer", "refused", "citations", "retrieved", "retained",
                         "verified", "retries", "termination", "latency_s"}


def test_refusal_is_200(cfg, index):
    with client_for(cfg, index) as client:
        r = client.post("/query", json={"question": "What does calendar.monthrange return?"})
    assert r.status_code == 200
    assert r.json()["refused"] is True


def test_validation_errors(cfg, index):
    with client_for(cfg, index) as client:
        assert client.post("/query", json={"question": "   "}).status_code == 422
        assert client.post("/query", json={}).status_code == 422
        assert client.post("/query", json=["a list"]).status_code == 422
        assert client.post("/query", json={"question": "x" * 5000}).status_code == 413
        assert client.post("/query", content="question=hi",
                           headers={"content-type": "text/plain"}).status_code == 415
        assert client.post("/query", content="{not json",
                           headers={"content-type": "application/json"}).status_code == 400


def test_model_down_is_503(cfg, index):
    class DownLLM(ScriptedLLM):
        def complete(self, *a, **k):
            raise ModelUnavailable("cannot reach Ollama")

    with client_for(cfg, index, llm=DownLLM()) as client:
        r = client.post("/query", json={"question": "What does Path.write_text do?"})
    assert r.status_code == 503
    assert "Traceback" not in r.text


def test_timeout_returns_504_quickly(cfg, index):
    class SlowLLM(ScriptedLLM):
        def complete(self, *a, **k):
            time.sleep(1)
            return super().complete(*a, **k)

    with client_for(cfg, index, llm=SlowLLM(), request_timeout_s=0.5) as client:
        start = time.perf_counter()
        r = client.post("/query", json={"question": "What does Path.write_text do?"})
        elapsed = time.perf_counter() - start
    assert r.status_code == 504
    assert r.json()["termination"] == "timeout"
    assert elapsed < 2.5
