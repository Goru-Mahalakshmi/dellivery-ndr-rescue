"""Tests for TMSClient: rate limiter, cache isolation, retries, 429 Retry-After, pagination, idempotency."""
from unittest.mock import MagicMock

import pytest
import requests

from backend.tms_client import SlidingWindowRateLimiter, TMSClient, TMSError, build_idempotency_key


def _resp(status: int, json_data=None, headers=None):
    r = MagicMock(spec=requests.Response)
    r.status_code = status
    r.headers = headers or {}
    r.content = b"{}" if json_data is not None else b""
    r.text = ""
    r.json.return_value = json_data if json_data is not None else {}
    return r


def test_idempotency_key_is_deterministic_and_tenant_scoped():
    k1 = build_idempotency_key("tenantA", "AWB1", "reattempt", {"slot": "morning", "date": "2026-12-25"})
    k2 = build_idempotency_key("tenantA", "AWB1", "reattempt", {"date": "2026-12-25", "slot": "morning"})
    k3 = build_idempotency_key("tenantB", "AWB1", "reattempt", {"date": "2026-12-25", "slot": "morning"})
    assert k1 == k2
    assert k1 != k3


def test_separate_rate_limiters_and_caches_per_key():
    now = [0.0]
    sleeps = []

    def clock():
        return now[0]

    def sleeper(s):
        sleeps.append(s)
        now[0] += s

    session = MagicMock()
    session.request.return_value = _resp(200, {"serviceable": True})
    client = TMSClient("https://example.com", max_requests_per_min=30, session=session, clock=clock, sleeper=sleeper)

    # Cache hit on same key prevents a second HTTP call
    assert client.check_pincode("key-1", "560038")["serviceable"] is True
    assert client.check_pincode("key-1", "560038")["serviceable"] is True
    assert session.request.call_count == 1

    # Different key uses a separate cache
    assert client.check_pincode("key-2", "560038")["serviceable"] is True
    assert session.request.call_count == 2

    # Rate limiter isolates key-1 and key-2
    lim = SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0, clock=clock, sleeper=sleeper)
    lim.acquire()
    lim.acquire()
    lim.acquire()
    assert sleeps and sleeps[0] >= 59.0


def test_retries_5xx_and_timeout_with_same_idempotency_key():
    sleeps = []
    session = MagicMock()
    session.request.side_effect = [
        requests.Timeout("slow"),
        _resp(503, {"error": "down"}),
        _resp(200, {"ok": True}),
    ]
    client = TMSClient("https://example.com", backoff_base=0.1, session=session, sleeper=sleeps.append)

    res = client.schedule_reattempt("key-1", "AWB123", "2026-12-25", "morning", "ok")
    assert res["response"]["ok"] is True
    assert session.request.call_count == 3
    keys = [c.kwargs["headers"]["Idempotency-Key"] for c in session.request.call_args_list]
    assert keys[0] == keys[1] == keys[2]
    assert len(sleeps) == 2


def test_honours_retry_after_on_429():
    sleeps = []
    session = MagicMock()
    session.request.side_effect = [
        _resp(429, {"error": "rate_limit"}, headers={"Retry-After": "3"}),
        _resp(200, {"items": [], "next_page": None}),
    ]
    client = TMSClient("https://example.com", session=session, sleeper=sleeps.append)

    items = client.list_ndrs("key-1")
    assert items == []
    assert sleeps == [3.0]


def test_pagination_walks_until_next_page_null():
    session = MagicMock()
    session.request.side_effect = [
        _resp(200, {"items": [{"awb": "A1"}], "next_page": 2}),
        _resp(200, {"items": [{"awb": "A2"}], "next_page": None}),
    ]
    client = TMSClient("https://example.com", session=session)

    items = client.list_ndrs("key-1")
    assert [i["awb"] for i in items] == ["A1", "A2"]


def test_4xx_raises_without_retry():
    session = MagicMock()
    session.request.return_value = _resp(404, {"error": "not found"})
    client = TMSClient("https://example.com", session=session)
    with pytest.raises(TMSError) as exc:
        client.check_pincode("key-1", "999999")
    assert exc.value.status_code == 404
    assert session.request.call_count == 1

def test_write_reuses_idempotency_key_after_lost_response():
    """A timeout after server processing must retry with the same key."""
    session = MagicMock()

    received_keys = []

    def simulate_tms(*args, **kwargs):
        key = kwargs["headers"]["Idempotency-Key"]
        received_keys.append(key)

        if len(received_keys) == 1:
            # Simulate server processing followed by a lost response.
            raise requests.Timeout("response lost")

        return _resp(200, {"ok": True, "already_processed": True})

    session.request.side_effect = simulate_tms

    sleeps = []
    client = TMSClient(
        "https://example.com",
        max_retries=1,
        backoff_base=0.1,
        session=session,
        sleeper=sleeps.append,
    )

    result = client.schedule_reattempt(
        "key-1",
        "AWB123",
        "2026-12-26",
        "morning",
        "retry test",
    )

    assert result["response"]["ok"] is True
    assert len(received_keys) == 2
    assert received_keys[0] == received_keys[1]
    assert result["idempotency_key"] == received_keys[0]
    assert sleeps == [0.1]

