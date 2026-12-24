"""Ops console KPI calculations."""
from __future__ import annotations

from statistics import median

from backend.models import Conversation

RESCUED_OUTCOMES = {"reattempt", "address_update", "prepaid"}
RESOLVED_STATES = {"RESOLVED", "OPTED_OUT", "CLOSED_ABUSE", "HANDED_TO_OPS"}


def compute_metrics(conversations: list[Conversation]) -> dict:
    contacted = len(conversations)
    resolved_convs = [c for c in conversations if c.state in RESOLVED_STATES]
    resolved = len(resolved_convs)
    rescued = sum(1 for c in conversations if c.outcome in RESCUED_OUTCOMES and c.state == "RESOLVED")
    rto_count = sum(1 for c in conversations if c.outcome == "rto" and c.state == "RESOLVED")
    opted_out = sum(1 for c in conversations if c.opt_out_flag or c.state == "OPTED_OUT")
    handed_to_ops = sum(1 for c in conversations if c.state == "HANDED_TO_OPS" or c.taken_over)

    durations_min = []
    for c in resolved_convs:
        if c.resolved_at and c.created_at:
            diff = (c.resolved_at - c.created_at).total_seconds() / 60.0
            if diff >= 0:
                durations_min.append(diff)

    total_cost_inr = sum(float(c.llm_cost_inr or 0.0) for c in conversations)
    rescued_pct = round((rescued / contacted) * 100.0, 1) if contacted else 0.0
    median_ttr_min = round(median(durations_min), 1) if durations_min else 0.0
    cost_per_rescued = round(total_cost_inr / rescued, 2) if rescued else 0.0

    return {
        "contacted": contacted,
        "resolved": resolved,
        "rescued": rescued,
        "rescued_pct": rescued_pct,
        "rto": rto_count,
        "opted_out": opted_out,
        "handed_to_ops": handed_to_ops,
        "median_time_to_resolve_min": median_ttr_min,
        "total_cost_inr": round(total_cost_inr, 2),
        "cost_per_rescued_inr": cost_per_rescued,
        "target_cost_inr": 10.0,
    }
