"""Small stand-ins for the local models so the graph and API can be tested
without Ollama running."""

import hashlib

import numpy as np

from rag.store import tokenize


class HashEmbedder:
    """Bag-of-words vectors via feature hashing. Crude, but deterministic."""

    def __init__(self, dim: int = 256):
        self.dim = dim

    def embed(self, texts, *, is_query=False):
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for tok in tokenize(text):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                out[row, h % self.dim] += 1.0
        return out / np.clip(np.linalg.norm(out, axis=1, keepdims=True), 1e-9, None)


class ScriptedLLM:
    """Answers each kind of prompt with a fixed reply (or a function of the prompt)."""

    def __init__(self, grade="1", rewrite="better query",
                 generate="It does what the passage says [1].", verify="YES"):
        self.replies = {"grade": grade, "rewrite": rewrite, "generate": generate, "verify": verify}
        self.calls: list[str] = []

    def complete(self, prompt, *, system="", max_tokens=256, json_mode=False):
        if "Which passages contain" in prompt:
            kind = "grade"
        elif "better search query" in prompt:
            kind = "rewrite"
        elif "Is everything the answer says" in prompt:
            kind = "verify"
        else:
            kind = "generate"
        self.calls.append(kind)
        reply = self.replies[kind]
        return reply(prompt) if callable(reply) else reply
