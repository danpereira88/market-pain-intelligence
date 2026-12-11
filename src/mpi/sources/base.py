from __future__ import annotations

import html
import re
from typing import Optional

from ..models import Document, Post, SearchHit, stable_id


class SourceUnavailable(Exception):
    """Credentials missing or platform not accessible under its terms."""


class SourceAdapter:
    name = "base"
    platform = "web"
    supports_search = False

    def search(self, query: str, limit: int = 20, options: Optional[dict] = None) -> list[SearchHit]:
        return []

    def handles(self, hit: SearchHit) -> bool:
        return hit.platform == self.platform

    def canonical_id(self, hit: SearchHit) -> str:
        return hit.external_id or hit.url

    def doc_from_hit(self, hit: SearchHit, project: str) -> Document:
        return Document(doc_id=stable_id("doc", self.platform, self.canonical_id(hit)), project=project,
                        platform=self.platform, url=hit.url, title=hit.title, external_id=hit.external_id,
                        published_at=hit.published_at, discovered_by_queries=[hit.query], snippet=hit.snippet)

    def retrieve(self, doc: Document, max_comments: int = 60) -> Document:  # pragma: no cover
        raise NotImplementedError


def html_to_text(s: Optional[str]) -> str:
    if not s:
        return ""
    s = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header|form)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip()


def post(post_id: str, author: Optional[str], text: str, **kw) -> Post:
    return Post(post_id=str(post_id), author=author, text=text, **kw)
