# Copyright 2026 Joe Glenn
"""HTTP with retries and pacing. The GitHub token is only ever sent to api.github.com."""
import json
import threading
import time
import urllib.request
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

GITHUB = "https://api.github.com/"
SEARCH_GAP = 2.1  # GitHub allows 30 searches a minute


class Client:
    def __init__(self, github_token="", opener=None, sleep=time.sleep):
        self._token, self._open, self._sleep = github_token, opener or urllib.request.urlopen, sleep
        self._search_lock, self._last_search = threading.Lock(), -SEARCH_GAP
        self.requests = 0

    def text(self, url, headers=None, data=None):
        parts = urlsplit(url)
        host = parts.hostname or ""
        if host == "reddit.com" or host.endswith(".reddit.com"):
            raise ValueError("Rising never requests Reddit")
        head = {"User-Agent": "rising-dashboard/1.0", **(headers or {})}
        if host == "api.github.com" and parts.scheme == "https":
            head["X-GitHub-Api-Version"] = "2026-03-10"
            if self._token:
                head["Authorization"] = f"Bearer {self._token}"
        for attempt in range(3):
            self.requests += 1
            try:
                with self._open(urllib.request.Request(url, data, head), timeout=20) as r:
                    return r.read().decode("utf-8", "replace")
            except HTTPError as e:
                limited = e.code == 403 and e.headers.get("Retry-After")
                e.close()
                if attempt == 2 or not (e.code == 429 or e.code >= 500 or limited):
                    raise
                wait = e.headers.get("Retry-After", "")
                self._sleep(min(int(wait), 120) if wait.isdigit() else 2 ** attempt)
            except (URLError, TimeoutError, HTTPException) as e:
                if attempt == 2:
                    raise OSError(str(e) or type(e).__name__) from e
                self._sleep(2 ** attempt)

    def json(self, url, headers=None, data=None):
        if data is not None:
            data, headers = json.dumps(data).encode(), {"Content-Type": "application/json", **(headers or {})}
        return json.loads(self.text(url, headers, data))

    def github(self, path):
        if path.startswith("search/"):
            with self._search_lock:
                gap = self._last_search + SEARCH_GAP - time.monotonic()
                if gap > 0:
                    self._sleep(gap)
                self._last_search = time.monotonic()
        return self.json(GITHUB + path)

    def graphql(self, query, variables):
        r = self.json(GITHUB + "graphql", data={"query": query, "variables": variables})
        if not r.get("data"):
            raise OSError((r.get("errors") or [{"message": "empty reply"}])[0]["message"])
        return r["data"]
