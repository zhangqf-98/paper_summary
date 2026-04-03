from __future__ import annotations

import json
import random
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.client import IncompleteRead


class HttpClient:
    def __init__(
        self,
        timeout: int = 20,
        retries: int = 3,
        backoff_base: float = 1.2,
        user_agent: str = "PaperSummaryCLI/1.0 (+https://example.local)",
        rate_limits: dict[str, float] | None = None,
    ) -> None:
        self.timeout = timeout
        self.retries = retries
        self.backoff_base = backoff_base
        self.user_agent = user_agent
        self.rate_limits = rate_limits or {}
        self._lock = threading.Lock()
        self._next_allowed_at: dict[str, float] = {}

    def get_text(self, url: str, headers: dict[str, str] | None = None) -> str:
        return self.request_text(url=url, method="GET", headers=headers)

    def get_json(self, url: str, headers: dict[str, str] | None = None) -> dict:
        text = self.request_text(url=url, method="GET", headers=headers)
        return json.loads(text)

    def post_json(self, url: str, payload: dict, headers: dict[str, str] | None = None) -> dict:
        merged_headers = {"Content-Type": "application/json"}
        if headers:
            merged_headers.update(headers)
        text = self.request_text(
            url=url,
            method="POST",
            headers=merged_headers,
            data=json.dumps(payload).encode("utf-8"),
        )
        return json.loads(text)

    def request_text(
        self,
        url: str,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        data: bytes | None = None,
    ) -> str:
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            self._respect_rate_limit(url)
            request_headers = {"User-Agent": self.user_agent}
            if headers:
                request_headers.update(headers)
            request = urllib.request.Request(url=url, method=method, data=data, headers=request_headers)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    charset = response.headers.get_content_charset("utf-8")
                    return response.read().decode(charset, errors="replace")
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, IncompleteRead, socket.timeout) as exc:
                last_error = exc
                if not self._should_retry(exc, attempt):
                    break
                time.sleep(self._backoff_seconds(attempt))
        if last_error is None:
            raise RuntimeError(f"Request failed without an explicit error: {url}")
        raise RuntimeError(f"Request failed for {url}: {last_error}") from last_error

    def _respect_rate_limit(self, url: str) -> None:
        host = urllib.parse.urlparse(url).netloc
        interval = self.rate_limits.get(host, self.rate_limits.get("*", 0.0))
        if interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait_seconds = max(0.0, self._next_allowed_at.get(host, now) - now)
            if wait_seconds > 0:
                time.sleep(wait_seconds)
            self._next_allowed_at[host] = time.monotonic() + interval

    def _should_retry(self, exc: Exception, attempt: int) -> bool:
        if attempt >= self.retries:
            return False
        if isinstance(exc, urllib.error.HTTPError):
            return exc.code == 429 or 500 <= exc.code < 600
        return True

    def _backoff_seconds(self, attempt: int) -> float:
        return self.backoff_base * (2 ** (attempt - 1)) + random.uniform(0.0, 0.3)