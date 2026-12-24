import React from "react";

export default function ShipmentTimeline({ shipment, writes, events, tmsTimeline }) {
  if (!shipment) return <div className="empty-state">Select a conversation</div>;
  return (
    <div className="timeline-pane">
      <h3>Shipment</h3>
      <div className="kv"><strong>AWB:</strong> {shipment.awb}</div>
      <div className="kv"><strong>Brand:</strong> {shipment.brand}</div>
      <div className="kv"><strong>Reason:</strong> {shipment.reason_code}</div>
      <div className="kv"><strong>Remark:</strong> {shipment.courier_remark || "-"}</div>
      <div className="kv"><strong>City/Pin:</strong> {shipment.city} {shipment.pincode}</div>
      <div className="kv"><strong>COD:</strong> ₹{shipment.cod_amount} ({shipment.payment_mode})</div>
      <div className="kv"><strong>Attempt:</strong> #{shipment.attempt_no} · Source: {shipment.source}</div>

      <h3>TMS Writes</h3>
      {writes.length === 0 ? (
        <div className="kv">No writes yet.</div>
      ) : (
        writes.map((w, i) => (
          <div className="timeline-item" key={i}>
            <div className="t-type">{w.action} · {w.status}</div>
            <div>Key: {w.idempotency_key} (tries: {w.attempts})</div>
            {w.last_error && <div className="error-msg">{w.last_error}</div>}
          </div>
        ))
      )}

      <h3>Local Events</h3>
      {events.map((e, i) => (
        <div className="timeline-item" key={i}>
          <div className="t-type">{e.event_type}</div>
          <div>{e.detail}</div>
          <div className="t-time">{e.created_at ? new Date(e.created_at).toLocaleString() : ""}</div>
        </div>
      ))}

      {tmsTimeline && tmsTimeline.length > 0 && (
        <>
          <h3>TMS Timeline</h3>
          {tmsTimeline.map((t, i) => (
            <div className="timeline-item" key={i}>
              <div className="t-type">{t.event || t.status || "update"}</div>
              <div>{t.note || t.remark || JSON.stringify(t)}</div>
            </div>
          ))}
        </>
      )}
    </div>
  );
}
