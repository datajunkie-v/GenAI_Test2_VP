"""LLM and embedding interfaces.

The graph and the index only talk to the two small protocols below, so a
different local model is a config change. The default backend is Ollama on
localhost; nothing here reaches outside the machine.
"""

from typing import Protocol

import httpx
import numpy as np


class ModelUnavailable(RuntimeError):
    """Raised when the local model server is down or the model is missing."""


class LLM(Protocol):
    def complete(self, prompt: str, *, system: str = "", max_tokens: int = 256,
                 json_mode: bool = False) -> str: ...


class Embedder(Protocol):
    def embed(self, texts: list[str], *, is_query: bool = False) -> np.ndarray: ...


def _check_pulled(client: httpx.Client, base_url: str, model: str) -> None:
    """Fails fast with ModelUnavailable if the server is down or the model is missing."""
    try:
        tags = client.get(f"{base_url}/api/tags", timeout=5).json()
    except httpx.HTTPError as e:
        raise ModelUnavailable(f"cannot reach Ollama at {base_url}: {e}") from e
    names = {m["name"] for m in tags.get("models", [])}
    if model not in names and f"{model}:latest" not in names:
        raise ModelUnavailable(f"model {model!r} is not pulled in Ollama")


class OllamaLLM:
    def __init__(self, model: str, base_url: str, options: dict | None = None,
                 timeout_s: float = 120):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.options = options or {}
        self.client = httpx.Client(timeout=timeout_s)

    def complete(self, prompt, *, system="", max_tokens=256, json_mode=False):
        messages = ([{"role": "system", "content": system}] if system else [])
        messages.append({"role": "user", "content": prompt})
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "keep_alive": "30m",
                   "options": {**self.options, "num_predict": max_tokens}}
        if json_mode:
            payload["format"] = "json"
        try:
            r = self.client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.TransportError as e:
            raise ModelUnavailable(f"cannot reach Ollama at {self.base_url}: {e}") from e
        if r.status_code == 404:
            raise ModelUnavailable(f"model {self.model!r} is not pulled in Ollama")
        r.raise_for_status()
        return r.json()["message"]["content"]

    def check(self) -> None:
        _check_pulled(self.client, self.base_url, self.model)


class OllamaEmbedder:
    def __init__(self, model: str, base_url: str, query_prefix: str = "",
                 doc_prefix: str = "", batch_size: int = 32, timeout_s: float = 120):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.query_prefix, self.doc_prefix = query_prefix, doc_prefix
        self.batch_size = batch_size
        self.client = httpx.Client(timeout=timeout_s)

    def embed(self, texts, *, is_query=False):
        prefix = self.query_prefix if is_query else self.doc_prefix
        vectors = []
        for start in range(0, len(texts), self.batch_size):
            batch = [prefix + t for t in texts[start:start + self.batch_size]]
            try:
                r = self.client.post(f"{self.base_url}/api/embed",
                                     json={"model": self.model, "input": batch})
            except httpx.TransportError as e:
                raise ModelUnavailable(f"cannot reach Ollama at {self.base_url}: {e}") from e
            if r.status_code == 404:
                raise ModelUnavailable(f"embedding model {self.model!r} is not pulled in Ollama")
            r.raise_for_status()
            vectors.extend(r.json()["embeddings"])
        arr = np.asarray(vectors, dtype=np.float32)
        return arr / np.clip(np.linalg.norm(arr, axis=1, keepdims=True), 1e-9, None)

    def check(self) -> None:
        _check_pulled(self.client, self.base_url, self.model)


def make_llm(cfg: dict) -> LLM:
    c = cfg["llm"]
    if c["provider"] == "ollama":
        # anything Ollama understands as a model option can be set in config
        options = {k: c[k] for k in ("temperature", "num_ctx", "num_thread", "num_gpu") if k in c}
        return OllamaLLM(c["model"], c["base_url"], options, c.get("timeout_s", 120))
    raise ValueError(f"unknown llm provider {c['provider']!r}")


def make_embedder(cfg: dict) -> Embedder:
    c = cfg["embeddings"]
    if c["provider"] == "ollama":
        return OllamaEmbedder(c["model"], c["base_url"], c.get("query_prefix", ""),
                              c.get("doc_prefix", ""), c.get("batch_size", 32),
                              c.get("timeout_s", 120))
    raise ValueError(f"unknown embeddings provider {c['provider']!r}")
