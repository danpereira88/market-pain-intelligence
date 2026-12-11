"""Product Hunt via the official GraphQL API v2 (developer token required). Discovery happens through
web search (site:producthunt.com); this adapter retrieves a product's launch post and its comments."""
from __future__ import annotations

import os
import re

from ..http import HttpClient, HttpError
from ..models import Document, Post, RetrievalStatus, utcnow
from .base import SourceAdapter, SourceUnavailable

API = "https://api.producthunt.com/v2/api/graphql"
SLUG_RX = re.compile(r"producthunt\.com/(?:posts|products)/([a-z0-9-]+)", re.I)


class ProductHuntSource(SourceAdapter):
    name = platform = "producthunt"

    def __init__(self, http: HttpClient):
        self.http = http
        self.token = os.environ.get("PRODUCTHUNT_TOKEN")
        if not self.token:
            raise SourceUnavailable("PRODUCTHUNT_TOKEN not set")

    def canonical_id(self, hit):
        m = SLUG_RX.search(hit.url)
        return m.group(1) if m else hit.url

    def retrieve(self, doc: Document, max_comments: int = 60) -> Document:
        m = SLUG_RX.search(doc.url)
        if not m:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, "no product slug in URL"
            return doc
        q = {"query": "query($s:String!,$n:Int!){post(slug:$s){id name tagline description createdAt url "
                      "comments(first:$n){edges{node{id body createdAt user{username}}}}}}",
             "variables": {"s": m.group(1), "n": min(max_comments, 50)}}
        try:
            data = self.http.request("POST", API, json_body=q, headers={"Authorization": f"Bearer {self.token}"})
        except HttpError as e:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, str(e)
            return doc
        p = (data.get("data") or {}).get("post")
        if not p:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, "post not found (API covers launch posts only)"
            return doc
        posts = [Post(post_id=p["id"], author=None, text=f"{p['name']}: {p.get('tagline','')}\n{p.get('description') or ''}",
                      published_at=p.get("createdAt"), url=p.get("url"))]
        for e in p["comments"]["edges"]:
            n = e["node"]
            posts.append(Post(post_id=n["id"], author=(n.get("user") or {}).get("username"), text=n.get("body", ""),
                              published_at=n.get("createdAt"), parent_id=p["id"]))
        doc.posts, doc.title, doc.retrieved_at, doc.status = posts, p["name"], utcnow(), RetrievalStatus.RETRIEVED
        return doc
