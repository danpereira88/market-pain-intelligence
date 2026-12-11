"""Offline fixture source + search used by tests and the mocked end-to-end demo.

The fixture corpus is a JSON list of documents (platform, url, title, posts[...]).
Search ranks documents by token overlap with the query, so the pipeline's query
generation genuinely influences what is "found"."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from ..embeddings import tokenize
from ..models import Document, Post, RetrievalStatus, SearchHit, utcnow
from .base import SourceAdapter


class FixtureCorpus:
    def __init__(self, path: str | Path):
        self.items = json.loads(Path(path).read_text(encoding="utf-8"))
        self.by_url = {i["url"]: i for i in self.items}

    def search(self, query: str, limit: int, platform: Optional[str] = None, provider: str = "fixture") -> list[SearchHit]:
        q = set(tokenize(query))
        scored = []
        for it in self.items:
            if platform and it["platform"] != platform:
                continue
            text = it.get("title", "") + " " + " ".join(p["text"] for p in it.get("posts", []))
            toks = set(tokenize(text))
            s = len(q & toks) / (len(q) or 1)
            if s >= 0.34:
                scored.append((s, it))
        scored.sort(key=lambda x: (-x[0], x[1]["url"]))
        return [SearchHit(url=it["url"], title=it.get("title", ""),
                          snippet=(it.get("snippet") or (it["posts"][0]["text"] if it.get("posts") else ""))[:300],
                          platform=it["platform"], query=query, provider=provider,
                          external_id=it.get("external_id"), published_at=it.get("published_at"))
                for _, it in scored[:limit]]


class FixtureSource(SourceAdapter):
    supports_search = True

    def __init__(self, corpus: FixtureCorpus, platform: str):
        self.corpus, self.platform, self.name = corpus, platform, platform

    def search(self, query, limit=20, options=None):
        return self.corpus.search(query, limit, platform=self.platform, provider=f"fixture_{self.platform}")

    def retrieve(self, doc: Document, max_comments: int = 60) -> Document:
        it = self.corpus.by_url.get(doc.url)
        if it is None or it.get("inaccessible"):
            doc.status = RetrievalStatus.FAILED
            doc.failure_reason = (it or {}).get("failure", "HTTP 404 (fixture missing)")
            return doc
        if it.get("restricted"):
            doc.status, doc.failure_reason = RetrievalStatus.SNIPPET_ONLY, it["restricted"]
            return doc
        doc.posts = [Post(**p) for p in it["posts"][: max_comments + 1]]
        doc.title = it.get("title", doc.title)
        doc.published_at = it.get("published_at")
        doc.retrieved_at, doc.status = utcnow(), RetrievalStatus.RETRIEVED
        return doc


class FixtureSearch:
    name = "mock"

    def __init__(self, corpus: FixtureCorpus):
        self.corpus = corpus

    def search(self, query, max_results=10, include_domains=None, exclude_domains=None):
        hits = self.corpus.search(query, max_results, provider="mock_search")
        if include_domains:
            hits = [h for h in hits if any(d in h.url for d in include_domains)]
        return hits
