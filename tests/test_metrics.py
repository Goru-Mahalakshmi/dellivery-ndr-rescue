"""Tests for Ops Console KPI metric calculations."""
from datetime import datetime, timedelta, timezone

from backend.metrics import compute_metrics
from backend.models import Conversation


def test_compute_metrics_values():
    t0 = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
    convs = [
        Conversation(state="RESOLVED", outcome="reattempt", created_at=t0, resolved_at=t0 + timedelta(minutes=20), llm_cost_inr=1.5),
        Conversation(state="RESOLVED", outcome="prepaid", created_at=t0, resolved_at=t0 + timedelta(minutes=40), llm_cost_inr=0.5),
        Conversation(state="RESOLVED", outcome="rto", created_at=t0, resolved_at=t0 + timedelta(minutes=60), llm_cost_inr=1.0),
        Conversation(state="HANDED_TO_OPS", outcome="no_reply", created_at=t0, resolved_at=t0 + timedelta(minutes=80), llm_cost_inr=1.0),
    ]
    m = compute_metrics(convs)
    assert m["contacted"] == 4
    assert m["resolved"] == 4
    assert m["rescued"] == 2
    assert m["rescued_pct"] == 50.0
    assert m["rto"] == 1
    assert m["median_time_to_resolve_min"] == 50.0
    assert m["cost_per_rescued_inr"] == 2.0
