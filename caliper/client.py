"""HTTP access to the Caliper public API (spec §2.3, §4.1, §4.3).

Standard-library ``urllib`` only. The token rides in the ``Authorization: Bearer``
header, never the query string. A 401 becomes an actionable ``ApiError`` rather
than a traceback; 429/5xx raise ``TransientError`` so the caller can back off.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

PAGE_LIMIT = 1000


class ApiError(Exception):
    """A terminal, user-actionable API failure (bad token, missing card)."""


class TransientError(Exception):
    """A retryable failure (429 / 5xx / network) — back off and retry."""


class Client:
    def __init__(self, base_url: str, token: str | None, timeout: float = 15.0):
        self.base = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _get(self, path: str) -> bytes:
        req = urllib.request.Request(self.base + path, method="GET")
        if self.token:
            req.add_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise ApiError(
                    "401 Unauthorized — the server rejected the access token.\n"
                    "Set a valid CALIPER_TOKEN (or [caliper] token in the config "
                    "file). Ask the operator for a fresh invite link if it was "
                    "revoked.") from None
            if exc.code == 404:
                raise ApiError(f"404 Not Found: {path} — "
                               "the server has nothing to serve there yet.") from None
            if exc.code == 429 or exc.code >= 500:
                raise TransientError(f"HTTP {exc.code} on {path}") from None
            raise ApiError(f"HTTP {exc.code} on {path}") from None
        except urllib.error.URLError as exc:
            raise TransientError(f"network error on {path}: {exc.reason}") from None

    # ---- typed reads ----------------------------------------------------
    def card(self) -> dict:
        return json.loads(self._get("/api/card"))

    def head(self) -> dict:
        return json.loads(self._get("/api/chain/head"))

    def ledger_page(self, after_seq: int = 0, limit: int = PAGE_LIMIT) -> list[str]:
        body = self._get(f"/api/ledger?after_seq={int(after_seq)}&limit={int(limit)}")
        return [ln for ln in body.decode("utf-8").splitlines() if ln.strip()]

    def ledger_all(self, after_seq: int = 0):
        """Page the full ledger from ``after_seq``, yielding raw NDJSON lines."""
        seq = after_seq
        while True:
            lines = self.ledger_page(seq, PAGE_LIMIT)
            if not lines:
                return
            for raw in lines:
                yield raw
                seq = max(seq, int(json.loads(raw)["seq"]))
            if len(lines) < PAGE_LIMIT:
                return


def backoff_sleep(attempt: int, base: float = 2.0, cap: float = 60.0,
                  sleep=time.sleep) -> float:
    """Exponential backoff for transient errors (§4.3). Returns the delay used."""
    delay = min(cap, base * (2 ** max(0, attempt)))
    sleep(delay)
    return delay
