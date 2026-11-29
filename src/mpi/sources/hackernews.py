"""Hacker News via the public Algolia API (no auth, free)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from ..http import HttpClient, HttpError
from ..models import Document, Post, RetrievalStatus, SearchHit, utcnow
from .base import SourceAdapter, html_to_text

API = "https://hn.algolia.com/api/v1"


class HackerNewsSource(SourceAdapter):
    name = platform = "hackernews"
    supports_search = True

    def __init__(self, http: HttpClient):
        self.http = http

    def search(self, query, limit=20, options=None):
        options = options or {}
        params = {"query": query, "hitsPerPage": min(limit, 50), "tags": options.get("tags", "(story,comment)")}
        if options.get("since_unix"):
            params["numericFilters"] = f"created_at_i>{int(options['since_unix'])}"
        data = self.http.get_json(f"{API}/search", params=params)
        hits = []
        for h in data.get("hits", []):
            story_id = h.get("story_id") or h.get("objectID")
            text = html_to_text(h.get("comment_text") or h.get("story_text") or "")
            hits.append(SearchHit(
                url=f"https://news.ycombinator.com/item?id={story_id}",
                title=h.get("title") or h.get("story_title") or "",
                snippet=text[:500], platform="hackernews", query=query, provider="hn_algolia",
                published_at=h.get("created_at"), external_id=str(story_id)))
        return hits

    def canonical_id(self, hit):
        if hit.external_id:
            return hit.external_id
        if "id=" in hit.url:
            return hit.url.split("id=")[-1].split("&")[0]
        return hit.url

    def retrieve(self, doc: Document, max_comments: int = 60) -> Document:
        item_id = doc.external_id or self.canonical_id(SearchHit(url=doc.url))
        try:
            item = self.http.get_json(f"{API}/items/{item_id}")
        except HttpError as e:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, str(e)
            return doc
        # If we were given a comment, climb to the story so the full discussion is stored.
        if item.get("type") == "comment" and item.get("story_id"):
            try:
                item = self.http.get_json(f"{API}/items/{item['story_id']}")
            except HttpError as e:
                doc.status, doc.failure_reason = RetrievalStatus.FAILED, str(e)
                return doc
        posts: list[Post] = []
        root_text = "\n".join(x for x in [item.get("title") or "", html_to_text(item.get("text"))] if x)
        posts.append(Post(post_id=str(item["id"]), author=item.get("author"), text=root_text,
                          published_at=item.get("created_at"), url=f"https://news.ycombinator.com/item?id={item['id']}",
                          score=item.get("points")))

        def walk(children, parent):
            for c in children or []:
                if len(posts) >= max_comments + 1:
                    return
                txt = html_to_text(c.get("text"))
                if txt and c.get("author"):
                    posts.append(Post(post_id=str(c["id"]), author=c.get("author"), text=txt, parent_id=str(parent),
                                      published_at=c.get("created_at"),
                                      url=f"https://news.ycombinator.com/item?id={c['id']}"))
                walk(c.get("children"), c["id"])

        walk(item.get("children"), item["id"])
        doc.external_id = str(item["id"])
        doc.title = item.get("title") or doc.title
        doc.published_at = item.get("created_at") or doc.published_at
        doc.posts = posts
        doc.retrieved_at = utcnow()
        doc.status = RetrievalStatus.RETRIEVED if root_text or len(posts) > 1 else RetrievalStatus.FAILED
        if doc.status == RetrievalStatus.FAILED:
            doc.failure_reason = "empty item"
        return doc
