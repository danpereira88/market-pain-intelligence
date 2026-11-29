"""Embedding providers. 'local' is free, deterministic and offline (hashed n-gram vectors);
'openai' uses an inexpensive hosted embedding model for better semantic grouping."""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Optional

import numpy as np

from ..budget import BudgetManager, estimate_tokens
from ..db import Store

_STOP = set("""a an the and or but if then so to of in on for with at by from as is are was were be been being it its this
that these those i me my we our you your he she they them their what which who whom how why when where do does did
done have has had having not no can could would should will just very really also than too more most much many some any
all into out up down over about again there here get got im ive dont cant its it's i'm i've don't can't""".split())


def _stem(w: str) -> str:
    for suf in ("ingly", "edly", "ing", "ied", "ies", "ed", "ly", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9][a-z0-9'+-]*", (text or "").lower())
    return [_stem(w) for w in words if w not in _STOP and len(w) > 1]


class LocalHashEmbedder:
    name = "local"
    model = "local"

    def __init__(self, dimensions: int = 512):
        self.dim = dimensions

    def _vec(self, text: str) -> np.ndarray:
        toks = tokenize(text)
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
        v = np.zeros(self.dim, dtype=np.float32)
        for f in feats:
            h = int.from_bytes(hashlib.md5(f.encode()).digest()[:8], "little")
            sign = 1.0 if (h >> 63) & 1 else -1.0
            v[h % self.dim] += sign * (0.6 if "_" in f else 1.0)
        v = np.sign(v) * np.log1p(np.abs(v))
        n = np.linalg.norm(v)
        return v / n if n > 0 else v

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.vstack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), dtype=np.float32)


class OpenAIEmbedder:
    name = "openai"

    def __init__(self, store: Store, budget: BudgetManager, model: str = "text-embedding-3-small",
                 dimensions: int = 512, api_key: Optional[str] = None):
        import openai

        self.client = openai.OpenAI(api_key=api_key or os.environ.get("OPENAI_API_KEY"))
        self.store, self.budget, self.model, self.dim = store, budget, model, dimensions

    def embed(self, texts: list[str]) -> np.ndarray:
        out: list[Optional[list[float]]] = [None] * len(texts)
        missing = []
        for i, t in enumerate(texts):
            key = hashlib.sha256(f"{self.model}|{self.dim}|{t}".encode()).hexdigest()
            c = self.store.cache_get("embedding", key)
            if c:
                out[i] = json.loads(c)
            else:
                missing.append((i, t, key))
        for start in range(0, len(missing), 128):
            batch = missing[start: start + 128]
            toks = sum(estimate_tokens(t) for _, t, _ in batch)
            cost, unc = self.budget.embedding_cost(self.model, toks)
            self.budget.check("openai", cost)
            resp = self.client.embeddings.create(model=self.model, input=[t for _, t, _ in batch],
                                                 dimensions=self.dim)
            used = resp.usage.total_tokens if resp.usage else toks
            cost, unc = self.budget.embedding_cost(self.model, used)
            self.budget.record("openai", "embedding", cost, model=self.model, input_tokens=used, estimated=unc)
            for (i, _, key), d in zip(batch, resp.data):
                out[i] = d.embedding
                self.store.cache_put("embedding", key, json.dumps(d.embedding))
        arr = np.array(out, dtype=np.float32)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1
        return arr / norms


def cosine_matrix(a: np.ndarray, b: Optional[np.ndarray] = None) -> np.ndarray:
    b = a if b is None else b
    return a @ b.T
