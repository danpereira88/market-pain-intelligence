"""Generic page fetcher for blogs and communities without an API (e.g. Indie Hackers).

* Honors robots.txt; never logs in or bypasses paywalls/anti-bot measures.
* Domains whose terms prohibit automated collection are not fetched; their search snippets are
  kept as SNIPPET_ONLY evidence leads, never as quoted evidence.
"""
from __future__ import annotations

from urllib.parse import urlparse

from ..http import HttpClient, HttpError
from ..models import Document, Post, RetrievalStatus, utcnow
from .base import SourceAdapter, html_to_text

RESTRICTED_DOMAINS = {
    "g2.com": "G2 terms prohibit scraping; review pages are kept as search snippets only",
    "capterra.com": "Capterra terms prohibit scraping; kept as search snippets only",
    "trustradius.com": "terms prohibit scraping",
    "linkedin.com": "login wall / terms prohibit scraping",
    "x.com": "login wall", "twitter.com": "login wall",
    "facebook.com": "login wall", "instagram.com": "login wall",
    "reddit.com": "Reddit content is only accessed through the official API",
    "producthunt.com": "Product Hunt content is only accessed through the official API",
    "medium.com": "metered paywall; snippet only",
}


def restricted_reason(url: str):
    host = urlparse(url).netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    for d, why in RESTRICTED_DOMAINS.items():
        if host == d or host.endswith("." + d):
            return why
    return None


class WebPageSource(SourceAdapter):
    name = "web"
    platform = "web"

    def __init__(self, http: HttpClient, min_chars: int = 300):
        self.http, self.min_chars = http, min_chars

    def handles(self, hit):
        return True

    def retrieve(self, doc: Document, max_comments: int = 60) -> Document:
        why = restricted_reason(doc.url)
        if why:
            doc.status = RetrievalStatus.SNIPPET_ONLY if doc.snippet else RetrievalStatus.RESTRICTED
            doc.failure_reason = why
            return doc
        try:
            if not self.http.allowed_by_robots(doc.url):
                doc.status, doc.failure_reason = RetrievalStatus.RESTRICTED, "disallowed by robots.txt"
                return doc
            html = self.http.request("GET", doc.url, expect="text")
        except HttpError as e:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, str(e)
            return doc
        text = html_to_text(html)
        if len(text) < self.min_chars:
            doc.status = RetrievalStatus.FAILED
            doc.failure_reason = "no extractable content (likely JavaScript-rendered page)"
            return doc
        # Generic pages: one post, author unknown unless the page states it (not guessed).
        doc.posts = [Post(post_id="page", author=None, text=text[:60000], url=doc.url)]
        doc.retrieved_at, doc.status = utcnow(), RetrievalStatus.RETRIEVED
        return doc
