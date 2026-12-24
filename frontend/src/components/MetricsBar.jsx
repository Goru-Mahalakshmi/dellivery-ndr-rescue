import React from "react";

export default function MetricsBar({ metrics }) {
  if (!metrics) return null;
  const cards = [
    { label: "Contacted", value: metrics.contacted, sub: "Total NDR chats" },
    { label: "Resolved", value: metrics.resolved, sub: `RTO: ${metrics.rto} · Ops: ${metrics.handed_to_ops}` },
    { label: "Rescued %", value: `${metrics.rescued_pct}%`, sub: `${metrics.rescued} rescued` },
    { label: "Median Resolve", value: `${metrics.median_time_to_resolve_min}m`, sub: "Target: < 120m" },
    {
      label: "Cost / Rescued",
      value: `₹${metrics.cost_per_rescued_inr}`,
      sub: `Target: < ₹${metrics.target_cost_inr} (total ₹${metrics.total_cost_inr})`,
    },
  ];
  return (
    <div className="metrics-bar">
      {cards.map((c) => (
        <div className="metric-card" key={c.label}>
          <div className="label">{c.label}</div>
          <div className="value">{c.value}</div>
          <div className="sub">{c.sub}</div>
        </div>
      ))}
    </div>
  );
}
