"""Polite HTTP client: caching, per-host rate limiting, robots.txt for generic pages, no auth bypassing."""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.robotparser
from typing import Any, Optional
from urllib.parse import urlparse

import requests

from .db import Store

DEFAULT_UA = "market-pain-intelligence/0.1 (research; respects robots.txt)"


class HttpError(Exception):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


class HttpClient:
    def __init__(self, store: Store, min_interval: float = 1.0, timeout: float = 25.0,
                 session: Optional[requests.Session] = None):
        self.store = store
        self.min_interval = min_interval
        self.timeout = timeout
        self.session = session or requests.Session()
        contact = os.environ.get("MPI_USER_AGENT_CONTACT")
        self.user_agent = f"{DEFAULT_UA} {contact}" if contact else DEFAULT_UA
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self.host_intervals: dict[str, float] = {}

    def _throttle(self, host: str) -> None:
        gap = self.host_intervals.get(host, self.min_interval)
        wait = self._last.get(host, 0) + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.monotonic()

    def _key(self, method: str, url: str, params: Any, body: Any) -> str:
        return hashlib.sha256(json.dumps([method, url, params, body], sort_keys=True, default=str).encode()).hexdigest()

    def request(self, method: str, url: str, *, params: Optional[dict] = None, json_body: Any = None,
                data: Any = None, headers: Optional[dict] = None, cache: bool = True, auth: Any = None,
                expect: str = "json") -> Any:
        key = self._key(method, url, params, json_body)
        if cache:
            hit = self.store.cache_get("http", key)
            if hit is not None:
                return json.loads(hit) if expect == "json" else hit
        host = urlparse(url).netloc
        self._throttle(host)
        h = {"User-Agent": self.user_agent}
        h.update(headers or {})
        for attempt in range(3):
            try:
                r = self.session.request(method, url, params=params, json=json_body, data=data, headers=h,
                                         timeout=self.timeout, auth=auth)
            except requests.RequestException as e:
                if attempt == 2:
                    raise HttpError(f"network error: {e}") from e
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == 2:
                    raise HttpError(f"HTTP {r.status_code} from {host}", r.status_code)
                retry_after = r.headers.get("Retry-After")
                time.sleep(min(float(retry_after) if retry_after and retry_after.isdigit() else 2 ** (attempt + 1), 60))
                continue
            if r.status_code in (401, 403):
                raise HttpError(f"access denied (HTTP {r.status_code}) — not bypassing", r.status_code)
            if r.status_code >= 400:
                raise HttpError(f"HTTP {r.status_code} from {host}", r.status_code)
            if expect == "json":
                val = r.json()
                if cache:
                    self.store.cache_put("http", key, json.dumps(val))
                return val
            text = r.text
            if cache:
                self.store.cache_put("http", key, text)
            return text
        raise HttpError("unreachable")

    def get_json(self, url: str, **kw: Any) -> Any:
        return self.request("GET", url, **kw)

    def allowed_by_robots(self, url: str) -> bool:
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        rp = self._robots.get(base)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            try:
                txt = self.request("GET", base + "/robots.txt", expect="text")
                rp.parse(txt.splitlines())
            except HttpError as e:
                if e.status in (401, 403):
                    rp.parse(["User-agent: *", "Disallow: /"])
                else:
                    rp.parse([])  # no robots.txt => allowed
            self._robots[base] = rp
        return rp.can_fetch(self.user_agent, url)
