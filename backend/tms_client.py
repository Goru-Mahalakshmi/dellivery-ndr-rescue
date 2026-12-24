"""Resilient client for the Dellivery TMS API.

Features:
- Separate 30 req/min rate limiter and TTL cache per API key (tenant hash).
- Retries 5xx responses and network timeouts with exponential backoff.
- Honours Retry-After header on HTTP 429.
- Handles GET /v1/ndr pagination automatically (next_page == null ends loop).
- Sends deterministic Idempotency-Key = sha256(tenant + awb + action + payload)
  on every write, reused across retries so double-booking cannot happen.
- Never logs raw API keys.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import deque
from typing import Any, Callable

import requests

from backend.security import tenant_hash

logger = logging.getLogger(__name__)


class TMSError(Exception):
    """Raised when a TMS call fails after retries or returns a 4xx error."""

    def __init__(self, message: str, status_code: int | None = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


def build_idempotency_key(api_key_tenant: str, awb: str, action: str, payload: dict[str, Any]) -> str:
    """Deterministic key reused on retries so a lost write response is safe to replay."""
    canonical = json.dumps(payload or {}, sort_keys=True, separators=(",", ":"))
    raw = f"{api_key_tenant}|{awb}|{action}|{canonical}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class SlidingWindowRateLimiter:
    """Allows at most `max_requests` per `window_seconds` (thread-safe)."""

    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._sleep = sleeper
        self._hits: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            wait = 0.0
            with self._lock:
                now = self._clock()
                while self._hits and (now - self._hits[0]) >= self.window_seconds:
                    self._hits.popleft()
                if len(self._hits) < self.max_requests:
                    self._hits.append(now)
                    return
                wait = self.window_seconds - (now - self._hits[0]) + 0.01
            self._sleep(max(wait, 0.01))


class TTLCache:
    """Small thread-safe in-memory TTL cache."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> tuple[bool, Any]:
        with self._lock:
            item = self._store.get(key)
            if not item:
                return False, None
            expires_at, value = item
            if self._clock() >= expires_at:
                del self._store[key]
                return False, None
            return True, value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        with self._lock:
            self._store[key] = (self._clock() + ttl_seconds, value)

    def clear_prefix(self, prefix: str) -> None:
        with self._lock:
            for k in [k for k in self._store if k.startswith(prefix)]:
                del self._store[k]


class TMSClient:
    """Multi-tenant TMS HTTP client. One instance safely serves many API keys."""

    def __init__(
        self,
        base_url: str,
        max_requests_per_min: int = 30,
        timeout_seconds: float = 10.0,
        max_retries: int = 4,
        backoff_base: float = 0.5,
        session: requests.Session | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ):
        self.base_url = base_url.rstrip("/")
        self.max_requests_per_min = max_requests_per_min
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._session = session or requests.Session()
        self._clock = clock
        self._sleep = sleeper
        self._limiters: dict[str, SlidingWindowRateLimiter] = {}
        self._caches: dict[str, TTLCache] = {}
        self._registry_lock = threading.Lock()

    def _get_limiter(self, tenant: str) -> SlidingWindowRateLimiter:
        with self._registry_lock:
            if tenant not in self._limiters:
                self._limiters[tenant] = SlidingWindowRateLimiter(
                    max_requests=self.max_requests_per_min,
                    window_seconds=60.0,
                    clock=self._clock,
                    sleeper=self._sleep,
                )
            return self._limiters[tenant]

    def _get_cache(self, tenant: str) -> TTLCache:
        with self._registry_lock:
            if tenant not in self._caches:
                self._caches[tenant] = TTLCache(clock=self._clock)
            return self._caches[tenant]

    @staticmethod
    def _parse_retry_after(header_val: str | None, fallback: float) -> float:
        if not header_val:
            return fallback
        try:
            return max(float(header_val), 0.1)
        except ValueError:
            return fallback

    def _request(
        self,
        method: str,
        path: str,
        api_key: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        cache_ttl: float = 0.0,
    ) -> dict[str, Any]:
        tenant = tenant_hash(api_key)
        cache_key = None
        cache = self._get_cache(tenant)

        if method == "GET" and cache_ttl > 0:
            cache_key = f"{path}?{json.dumps(params or {}, sort_keys=True)}"
            hit, value = cache.get(cache_key)
            if hit:
                return value

        url = f"{self.base_url}{path}"
        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        limiter = self._get_limiter(tenant)
        last_err: Exception | None = None

        for attempt in range(self.max_retries + 1):
            limiter.acquire()
            try:
                resp = self._session.request(
                    method,
                    url,
                    params=params,
                    json=json_body,
                    headers=headers,
                    timeout=self.timeout_seconds,
                )
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_err = exc
                logger.warning(
                    "TMS %s %s tenant=%s network error attempt=%d/%d: %s",
                    method, path, tenant, attempt + 1, self.max_retries + 1, type(exc).__name__,
                )
                if attempt < self.max_retries:
                    self._sleep(self.backoff_base * (2 ** attempt))
                    continue
                raise TMSError(f"TMS request failed after retries: {type(exc).__name__}") from exc

            status = resp.status_code

            if status == 429:
                wait = self._parse_retry_after(
                    resp.headers.get("Retry-After"),
                    self.backoff_base * (2 ** attempt),
                )
                logger.warning(
                    "TMS 429 tenant=%s path=%s retry_after=%.2fs attempt=%d",
                    tenant, path, wait, attempt + 1,
                )
                if attempt < self.max_retries:
                    self._sleep(wait)
                    continue
                raise TMSError("TMS rate limited (429)", status_code=429)

            if status >= 500:
                logger.warning(
                    "TMS %d tenant=%s path=%s attempt=%d/%d",
                    status, tenant, path, attempt + 1, self.max_retries + 1,
                )
                if attempt < self.max_retries:
                    self._sleep(self.backoff_base * (2 ** attempt))
                    continue
                raise TMSError(f"TMS server error ({status})", status_code=status)

            try:
                data = resp.json() if resp.content else {}
            except ValueError:
                data = {"raw": resp.text[:300]}

            if 400 <= status < 500:
                raise TMSError(f"TMS client error ({status})", status_code=status, payload=data)

            if cache_key and cache_ttl > 0:
                cache.set(cache_key, data, cache_ttl)
            return data

        raise TMSError(f"TMS request exhausted retries: {last_err}")

    # ---------------- Read endpoints ----------------

    def list_ndrs(
        self,
        api_key: str,
        status: str = "open",
        per_page: int = 50,
        max_pages: int | None = None,
    ) -> list[dict[str, Any]]:
        """Walks all pages until next_page is null."""
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            data = self._request(
                "GET",
                "/v1/ndr",
                api_key,
                params={"status": status, "page": page, "per_page": per_page},
            )
            page_items = data.get("items") or data.get("data") or data.get("results") or []
            if isinstance(data, list):
                items.extend(data)
                break
            items.extend(page_items)
            next_page = data.get("next_page")
            if not next_page:
                break
            if max_pages and page >= max_pages:
                break
            page = next_page
        return items

    def get_ndr_by_awb(self, api_key: str, awb: str) -> dict[str, Any] | None:
        data = self._request("GET", "/v1/ndr", api_key, params={"awb": awb}, cache_ttl=15.0)
        if isinstance(data, list):
            return data[0] if data else None
        items = data.get("items") or data.get("data") or data.get("results") or []
        return items[0] if items else (data if data.get("awb") else None)

    def get_shipment(self, api_key: str, awb: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/shipments/{awb}", api_key, cache_ttl=15.0)

    def check_pincode(self, api_key: str, pincode: str) -> dict[str, Any]:
        """Pincode serviceability is cached longer per tenant (10 min)."""
        return self._request("GET", f"/v1/pincodes/{pincode}", api_key, cache_ttl=600.0)

    # ---------------- Write endpoints (idempotent) ----------------

    def _write(self, api_key: str, awb: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        tenant = tenant_hash(api_key)
        idem_key = build_idempotency_key(tenant, awb, action, payload)
        resp = self._request(
            "POST",
            f"/v1/shipments/{awb}/{action}",
            api_key,
            json_body=payload,
            idempotency_key=idem_key,
        )
        # Invalidate cached shipment & NDR reads for this tenant after a write
        cache = self._get_cache(tenant)
        cache.clear_prefix(f"/v1/shipments/{awb}")
        cache.clear_prefix("/v1/ndr")
        return {"idempotency_key": idem_key, "response": resp}

    def schedule_reattempt(self, api_key: str, awb: str, date_str: str, slot: str, note: str = "") -> dict[str, Any]:
        return self._write(api_key, awb, "reattempt", {"date": date_str, "slot": slot, "note": note})

    def update_address(
        self, api_key: str, awb: str, line1: str, landmark: str, city: str, pincode: str
    ) -> dict[str, Any]:
        return self._write(
            api_key,
            awb,
            "address",
            {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode},
        )

    def switch_to_prepaid(self, api_key: str, awb: str) -> dict[str, Any]:
        return self._write(api_key, awb, "payment-mode", {"mode": "prepaid"})

    def mark_rto(self, api_key: str, awb: str, reason: str) -> dict[str, Any]:
        return self._write(api_key, awb, "rto", {"reason": reason})

    def opt_out(self, api_key: str, awb: str) -> dict[str, Any]:
        return self._write(api_key, awb, "opt-out", {})

    def register_webhook(self, api_key: str, url: str) -> dict[str, Any]:
        return self._request("POST", "/v1/webhooks", api_key, json_body={"url": url})

    def create_sandbox_ndr(
        self, api_key: str, reason_code: str, language: str | None = None, customer_name: str = "Test Customer"
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"reason_code": reason_code, "customer_name": customer_name}
        if language:
            body["language"] = language
        return self._request("POST", "/v1/sandbox/ndr", api_key, json_body=body)
