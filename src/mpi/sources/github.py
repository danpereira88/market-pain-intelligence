"""GitHub issues (REST) and discussions (GraphQL, token required). Stars are never used as demand evidence."""
from __future__ import annotations

import os
import re
from typing import Optional

from ..http import HttpClient, HttpError
from ..models import Document, Post, RetrievalStatus, SearchHit, utcnow
from .base import SourceAdapter

API = "https://api.github.com"
ISSUE_RX = re.compile(r"github\.com/([^/]+)/([^/]+)/(issues|discussions)/(\d+)")


class GitHubSource(SourceAdapter):
    name = platform = "github"
    supports_search = True

    def __init__(self, http: HttpClient, token: Optional[str] = None):
        self.http = http
        self.token = token or os.environ.get("GITHUB_TOKEN")
        # unauthenticated search: 10 req/min; authenticated: 30 req/min
        http.host_intervals["api.github.com"] = 2.5 if self.token else 6.5

    def _headers(self):
        h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def search(self, query, limit=20, options=None):
        options = options or {}
        q = query + " " + options.get("qualifiers", "is:issue")
        data = self.http.get_json(f"{API}/search/issues", params={"q": q, "per_page": min(limit, 50)},
                                  headers=self._headers())
        hits = [SearchHit(url=i["html_url"], title=i.get("title", ""), snippet=(i.get("body") or "")[:500],
                          platform="github", query=query, provider="github_search", published_at=i.get("created_at"))
                for i in data.get("items", [])]
        if self.token and options.get("discussions", True):
            hits += self._search_discussions(query, min(limit, 20))
        return hits

    def _search_discussions(self, query, limit):
        gql = {"query": "query($q:String!,$n:Int!){search(query:$q,type:DISCUSSION,first:$n){nodes{... on Discussion"
                        "{url title bodyText createdAt}}}}", "variables": {"q": query, "n": limit}}
        try:
            data = self.http.request("POST", f"{API}/graphql", json_body=gql, headers=self._headers())
        except HttpError:
            return []
        nodes = (data.get("data") or {}).get("search", {}).get("nodes", [])
        return [SearchHit(url=n["url"], title=n.get("title", ""), snippet=(n.get("bodyText") or "")[:500],
                          platform="github", query=query, provider="github_graphql", published_at=n.get("createdAt"))
                for n in nodes if n]

    def canonical_id(self, hit):
        m = ISSUE_RX.search(hit.url)
        return "/".join(m.groups()) if m else hit.url

    def retrieve(self, doc: Document, max_comments: int = 60) -> Document:
        m = ISSUE_RX.search(doc.url)
        if not m:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, "not an issue/discussion URL"
            return doc
        owner, repo, kind, num = m.groups()
        try:
            if kind == "issues":
                issue = self.http.get_json(f"{API}/repos/{owner}/{repo}/issues/{num}", headers=self._headers())
                comments = self.http.get_json(f"{API}/repos/{owner}/{repo}/issues/{num}/comments",
                                              params={"per_page": min(max_comments, 100)}, headers=self._headers())
                posts = [Post(post_id=str(issue["id"]), author=(issue.get("user") or {}).get("login"),
                              text=f"{issue.get('title','')}\n{issue.get('body') or ''}".strip(),
                              published_at=issue.get("created_at"), url=issue.get("html_url"))]
                posts += [Post(post_id=str(c["id"]), author=(c.get("user") or {}).get("login"), text=c.get("body") or "",
                               published_at=c.get("created_at"), url=c.get("html_url"), parent_id=str(issue["id"]))
                          for c in comments[:max_comments] if c.get("body")]
                doc.title = issue.get("title", doc.title)
                doc.published_at = issue.get("created_at")
            else:
                if not self.token:
                    doc.status, doc.failure_reason = RetrievalStatus.RESTRICTED, "GITHUB_TOKEN required for discussions"
                    return doc
                gql = {"query": "query($o:String!,$r:String!,$n:Int!,$c:Int!){repository(owner:$o,name:$r){discussion(number:$n)"
                                "{id title bodyText createdAt url author{login} comments(first:$c){nodes{id bodyText createdAt url author{login}}}}}}",
                       "variables": {"o": owner, "r": repo, "n": int(num), "c": min(max_comments, 100)}}
                data = self.http.request("POST", f"{API}/graphql", json_body=gql, headers=self._headers())
                d = ((data.get("data") or {}).get("repository") or {}).get("discussion")
                if not d:
                    doc.status, doc.failure_reason = RetrievalStatus.FAILED, "discussion not found"
                    return doc
                posts = [Post(post_id=d["id"], author=(d.get("author") or {}).get("login"),
                              text=f"{d['title']}\n{d.get('bodyText','')}", published_at=d.get("createdAt"), url=d["url"])]
                posts += [Post(post_id=c["id"], author=(c.get("author") or {}).get("login"), text=c.get("bodyText", ""),
                               published_at=c.get("createdAt"), url=c.get("url"), parent_id=d["id"])
                          for c in d["comments"]["nodes"] if c.get("bodyText")]
                doc.title, doc.published_at = d["title"], d.get("createdAt")
        except HttpError as e:
            doc.status, doc.failure_reason = RetrievalStatus.FAILED, str(e)
            return doc
        doc.posts, doc.retrieved_at, doc.status = posts, utcnow(), RetrievalStatus.RETRIEVED
        return doc
