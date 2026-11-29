"""Reddit via the official OAuth Data API only (app-only client credentials).

Without REDDIT_CLIENT_ID/SECRET the adapter reports itself unavailable; Reddit URLs found by web
search are then stored as snippet-only and never scraped."""
from __future__ import annotations

import os
import re
import time
from typing import Optional

from ..http import HttpClient, HttpError
from ..models import Document, Post, RetrievalStatus, SearchHit, utcnow
from .base import SourceAdapter, SourceUnavailable

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
API = "https://oauth.reddit.com"
POST_RX = re.compile(r"reddit\.com/r/([^/]+)/comments/([a-z0-9]+)", re.I)


class RedditSource(SourceAdapter):
    name = platform = "reddit"
    supports_search = True

    def __init__(self, http: HttpClient):
        self.http = http
        self.cid = os.environ.get("REDDIT_CLIENT_ID")
        self.secret = os.environ.get("REDDIT_CLIENT_SECRET")
        self.ua = os.environ.get("REDDIT_USER_AGENT")
        if not (self.cid and self.secret and self.ua):
            raise SourceUnavailable("Reddit API credentials (REDDIT_CLIENT_ID/SECRET/USER_AGENT) not set")
        self._token: Optional[str] = None
        self._exp = 0.0
        http.host_intervals["oauth.reddit.com"] = 1.0  # stay well under 100 QPM

    def _auth(self) -> dict:
        if not self._token or time.time() > self._exp - 60:
            import requests

            r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials"}, auth=(self.cid, self.secret),
                              headers={"User-Agent": self.ua}, timeout=20)
            if r.status_code != 200:
                raise HttpError(f"Reddit auth failed: HTTP {r.status_code}", r.status_code)
            j = r.json()
            self._token, self._exp = j["access_token"], time.time() + j.get("expires_in", 3600)
        return {"Authorization": f"bearer {self._token}", "User-Agent": self.ua}

    def search(self, query, limit=20, options=None):
        options = options or {}
        subs = options.get("subreddits") or []
        targets = subs or [None]
        hits = []
        for sub in targets:
            url = f"{API}/r/{sub}/search" if sub else f"{API}/search"
            params = {"q": query, "limit": min(limit, 50), "sort": "relevance", "t": options.get("time", "year"),
                      "type": "link"}
            if sub:
                params["restrict_sr"] = 1
            data = self.http.get_json(url, params=params, headers=self._auth())
            for ch in data.get("data", {}).get("children", []):
                d = ch["data"]
                hits.append(SearchHit(url="https://www.reddit.com" + d["permalink"], title=d.get("title", ""),
                                      snippet=(d.get("selftext") or "")[:500], platform="reddit", query=query,
                                      provider="reddit_api", external_id=d.get("id"),
                                      published_at=str(d.get("created_utc"))))
        return hits

    def canonical_id(self, hit):
        m = POST_RX.search(hit.url)
        return m.group(2) if m else (hit.external_id or hit.url)

    def retrieve(self, doc: Document, max_comments: int = 60) -> Document:
        m = POST_RX.search(doc.url)
        pid = m.group(2) if m else doc.external_id
        if not pid:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, "not a reddit post URL"
            return doc
        try:
            data = self.http.get_json(f"{API}/comments/{pid}", params={"limit": max_comments, "depth": 4,
                                                                       "raw_json": 1}, headers=self._auth())
        except HttpError as e:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, str(e)
            return doc
        p = data[0]["data"]["children"][0]["data"]
        posts = [Post(post_id=p["id"], author=p.get("author"), text=f"{p.get('title','')}\n{p.get('selftext','')}".strip(),
                      published_at=str(p.get("created_utc")), url="https://www.reddit.com" + p["permalink"],
                      score=p.get("score"))]

        def walk(children, parent):
            for ch in children:
                if ch.get("kind") != "t1" or len(posts) > max_comments:
                    continue
                c = ch["data"]
                body = c.get("body") or ""
                if body and body not in ("[deleted]", "[removed]"):
                    posts.append(Post(post_id=c["id"], author=c.get("author"), text=body, parent_id=parent,
                                      published_at=str(c.get("created_utc")),
                                      url="https://www.reddit.com" + c.get("permalink", "")))
                rep = c.get("replies")
                if isinstance(rep, dict):
                    walk(rep["data"]["children"], c["id"])

        walk(data[1]["data"]["children"], p["id"])
        doc.external_id, doc.title, doc.posts = p["id"], p.get("title", doc.title), posts
        doc.retrieved_at, doc.status = utcnow(), RetrievalStatus.RETRIEVED
        return doc
