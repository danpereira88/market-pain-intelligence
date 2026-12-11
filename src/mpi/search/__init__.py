"""Web search providers (configurable). Used for broad discovery across sites without a direct API."""
from __future__ import annotations

import os
from typing import Optional
from urllib.parse import urlparse

from ..budget import BudgetManager
from ..http import HttpClient, HttpError
from ..models import SearchHit

PLATFORM_DOMAINS = {
    "news.ycombinator.com": "hackernews",
    "reddit.com": "reddit",
    "github.com": "github",
    "indiehackers.com": "indiehackers",
    "producthunt.com": "producthunt",
    "g2.com": "g2",
    "capterra.com": "capterra",
}


def platform_for_url(url: str) -> str:
    host = urlparse(url).netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    for dom, plat in PLATFORM_DOMAINS.items():
        if host == dom or host.endswith("." + dom):
            return plat
    return "web"


class SearchProvider:
    name = "base"

    def search(self, query: str, max_results: int = 10, include_domains: Optional[list[str]] = None,
               exclude_domains: Optional[list[str]] = None) -> list[SearchHit]:  # pragma: no cover
        raise NotImplementedError


class TavilySearch(SearchProvider):
    name = "tavily"
    URL = "https://api.tavily.com/search"

    def __init__(self, http: HttpClient, budget: BudgetManager, api_key: Optional[str] = None):
        self.http, self.budget = http, budget
        self.key = api_key or os.environ.get("TAVILY_API_KEY")
        if not self.key:
            raise HttpError("TAVILY_API_KEY not set")

    def search(self, query, max_results=10, include_domains=None, exclude_domains=None):
        body = {"query": query, "max_results": max_results, "search_depth": "basic", "include_answer": False}
        if include_domains:
            body["include_domains"] = include_domains
        if exclude_domains:
            body["exclude_domains"] = exclude_domains
        key = self.http._key("POST", self.URL, None, body)
        cached = self.http.store.cache_get("http", key) is not None
        if not cached:
            cost, unc = self.budget.search_cost(self.name)
            self.budget.check(self.name, cost)
        data = self.http.request("POST", self.URL, json_body=body,
                                 headers={"Authorization": f"Bearer {self.key}"})
        cost, unc = self.budget.search_cost(self.name)
        self.budget.record(self.name, "search", 0.0 if cached else cost, estimated=True, cached=cached)
        return [SearchHit(url=r["url"], title=r.get("title", ""), snippet=r.get("content", "")[:1000],
                          platform=platform_for_url(r["url"]), query=query, provider=self.name,
                          published_at=r.get("published_date"))
                for r in data.get("results", [])]


class BraveSearch(SearchProvider):
    name = "brave"
    URL = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, http: HttpClient, budget: BudgetManager, api_key: Optional[str] = None):
        self.http, self.budget = http, budget
        self.key = api_key or os.environ.get("BRAVE_SEARCH_API_KEY")
        if not self.key:
            raise HttpError("BRAVE_SEARCH_API_KEY not set")

    def search(self, query, max_results=10, include_domains=None, exclude_domains=None):
        q = query
        if include_domains:
            q += " (" + " OR ".join(f"site:{d}" for d in include_domains) + ")"
        for d in exclude_domains or []:
            q += f" -site:{d}"
        params = {"q": q, "count": min(max_results, 20)}
        key = self.http._key("GET", self.URL, params, None)
        cached = self.http.store.cache_get("http", key) is not None
        if not cached:
            cost, _ = self.budget.search_cost(self.name)
            self.budget.check(self.name, cost)
        data = self.http.get_json(self.URL, params=params, headers={"X-Subscription-Token": self.key,
                                                                    "Accept": "application/json"})
        cost, _ = self.budget.search_cost(self.name)
        self.budget.record(self.name, "search", 0.0 if cached else cost, estimated=True, cached=cached)
        return [SearchHit(url=r["url"], title=r.get("title", ""), snippet=r.get("description", "")[:1000],
                          platform=platform_for_url(r["url"]), query=query, provider=self.name,
                          published_at=r.get("page_age"))
                for r in data.get("web", {}).get("results", [])]
