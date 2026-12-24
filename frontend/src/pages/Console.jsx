import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import ChatBubble from "../components/ChatBubble.jsx";
import MetricsBar from "../components/MetricsBar.jsx";
import ShipmentTimeline from "../components/ShipmentTimeline.jsx";

export default function Console({ user, onLogout }) {
  const [metrics, setMetrics] = useState(null);
  const [brands, setBrands] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [replyText, setReplyText] = useState("");
  const [pollStatus, setPollStatus] = useState("");
  const [filters, setFilters] = useState({
    search: "",
    state: "",
    reason_code: "",
    language: "",
    brand: "",
    outcome: "",
  });

  async function refreshList() {
    try {
      const [m, c] = await Promise.all([api.metrics(), api.listConversations(filters)]);
      setMetrics(m);
      setConversations(c.conversations || []);
    } catch (err) {
      if (err.status === 401) onLogout();
    }
  }

  async function refreshDetail(id) {
    if (!id) return;
    try {
      const d = await api.getConversation(id);
      setDetail(d);
    } catch (err) {
      if (err.status === 401) onLogout();
    }
  }

  useEffect(() => {
    api.brands().then((d) => setBrands(d.brands || [])).catch(() => {});
  }, []);

  useEffect(() => {
    refreshList();
    const timer = setInterval(refreshList, 10000);
    return () => clearInterval(timer);
  }, [filters]);

  useEffect(() => {
    if (!selectedId) return;
    refreshDetail(selectedId);
    const timer = setInterval(() => refreshDetail(selectedId), 10000);
    return () => clearInterval(timer);
  }, [selectedId]);

  async function toggleTakeover() {
    if (!detail) return;
    await api.setTakeover(detail.conversation.id, !detail.conversation.taken_over);
    await refreshDetail(detail.conversation.id);
    await refreshList();
  }

  async function sendOpsReply(e) {
    e.preventDefault();
    if (!detail || !replyText.trim()) return;
    await api.opsReply(detail.conversation.id, replyText.trim());
    setReplyText("");
    await refreshDetail(detail.conversation.id);
    await refreshList();
  }

  async function sendReminder() {
    if (!detail) return;
    await api.opsRemind(detail.conversation.id);
    await refreshDetail(detail.conversation.id);
    await refreshList();
  }

  async function handlePoll() {
    setPollStatus("Polling...");
    try {
      const res = await api.pollNdrs();
      setPollStatus(`Polled ${res.polled}, new ${res.conversations_created}`);
      await refreshList();
    } catch (err) {
      setPollStatus(err.message);
    }
  }

  return (
    <div>
      <header className="topbar">
        <h1>Dellivery NDR Rescue · Ops Console</h1>
        <div className="topbar-actions">
          {pollStatus && <span>{pollStatus}</span>}
          <button className="btn-secondary" onClick={handlePoll}>Poll TMS</button>
          <span>{user?.name}</span>
          <button className="btn-secondary" onClick={onLogout}>Logout</button>
        </div>
      </header>

      <MetricsBar metrics={metrics} />

      <div className="console-grid">
        {/* Left: Filters + Live List */}
        <div className="pane">
          <div className="filters">
            <input
              placeholder="Search AWB..."
              value={filters.search}
              onChange={(e) => setFilters({ ...filters, search: e.target.value })}
            />
            <div className="filters-row">
              <select value={filters.state} onChange={(e) => setFilters({ ...filters, state: e.target.value })}>
                <option value="">All states</option>
                <option value="OPEN">OPEN</option>
                <option value="AWAITING_DETAIL">AWAITING_DETAIL</option>
                <option value="AWAITING_CONFIRM">AWAITING_CONFIRM</option>
                <option value="REMINDED">REMINDED</option>
                <option value="HANDED_TO_OPS">HANDED_TO_OPS</option>
                <option value="RESOLVED">RESOLVED</option>
                <option value="OPTED_OUT">OPTED_OUT</option>
                <option value="CLOSED_ABUSE">CLOSED_ABUSE</option>
              </select>
              <select value={filters.language} onChange={(e) => setFilters({ ...filters, language: e.target.value })}>
                <option value="">All langs</option>
                <option value="en">English</option>
                <option value="hi">Hindi</option>
                <option value="hinglish">Hinglish</option>
                <option value="ta">Tamil</option>
              </select>
            </div>
            <div className="filters-row">
              <select value={filters.reason_code} onChange={(e) => setFilters({ ...filters, reason_code: e.target.value })}>
                <option value="">All reasons</option>
                <option value="CUSTOMER_NOT_REACHABLE">Not reachable</option>
                <option value="FUTURE_DELIVERY_REQUESTED">Future delivery</option>
                <option value="ADDRESS_ISSUE">Address issue</option>
                <option value="COD_NOT_READY">COD not ready</option>
                <option value="CUSTOMER_REFUSED">Refused</option>
              </select>
              <select value={filters.outcome} onChange={(e) => setFilters({ ...filters, outcome: e.target.value })}>
                <option value="">All outcomes</option>
                <option value="reattempt">Re-attempt</option>
                <option value="address_update">Address update</option>
                <option value="prepaid">Prepaid</option>
                <option value="rto">RTO</option>
                <option value="opt_out">Opt-out</option>
                <option value="close_politely">Abuse closed</option>
                <option value="no_reply">No reply</option>
              </select>
            </div>
            <select value={filters.brand} onChange={(e) => setFilters({ ...filters, brand: e.target.value })}>
              <option value="">All brands</option>
              {brands.map((b) => (
                <option key={b} value={b}>{b}</option>
              ))}
            </select>
          </div>

          {conversations.length === 0 ? (
            <div className="empty-state">No conversations yet. Poll TMS or run eval hooks.</div>
          ) : (
            conversations.map((c) => (
              <div
                key={c.id}
                className={`conv-item ${selectedId === c.id ? "active" : ""}`}
                onClick={() => setSelectedId(c.id)}
              >
                <div className="conv-top">
                  <span>{c.awb}</span>
                  <span className={`badge ${c.state}`}>{c.state}</span>
                </div>
                <div className="conv-meta">
                  {c.brand} · {c.reason_code} · {c.language}
                  {c.taken_over && <span className="badge takeover">HUMAN</span>}
                </div>
                <div className="conv-preview">{c.last_message}</div>
              </div>
            ))
          )}
        </div>

        {/* Middle: Conversation view */}
        <div className="chat-pane">
          {!detail ? (
            <div className="empty-state">Select a conversation to view chat &amp; take over</div>
          ) : (
            <>
              <div className="chat-header">
                <div>
                  <strong>{detail.shipment.awb}</strong> ({detail.shipment.brand})
                  <span className={`badge ${detail.conversation.state}`}>{detail.conversation.state}</span>
                  {detail.conversation.outcome && <span className="badge">{detail.conversation.outcome}</span>}
                </div>
                <div style={{ display: "flex", gap: 6 }}>
                  <a className="btn-secondary" href={`/chat/${detail.conversation.id}`} target="_blank" rel="noreferrer">
                    Customer View
                  </a>
                  <button className="btn-secondary" onClick={sendReminder}>
                    {detail.conversation.reminder_sent ? "Hand to Ops" : "Send Reminder"}
                  </button>
                  <button className="btn-warn" onClick={toggleTakeover}>
                    {detail.conversation.taken_over ? "Resume Bot" : "Take Over"}
                  </button>
                </div>
              </div>

              <div className="chat-messages">
                {detail.messages.map((m) => (
                  <ChatBubble key={m.id} msg={m} />
                ))}
              </div>

              <form className="chat-input" onSubmit={sendOpsReply}>
                <input
                  placeholder={
                    detail.conversation.opt_out_flag
                      ? "Customer opted out — messaging disabled"
                      : "Reply as Ops agent (auto-pauses bot)..."
                  }
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  disabled={detail.conversation.opt_out_flag}
                />
                <button type="submit" disabled={detail.conversation.opt_out_flag}>Send</button>
              </form>
            </>
          )}
        </div>

        {/* Right: Shipment timeline */}
        <ShipmentTimeline
          shipment={detail?.shipment}
          writes={detail?.writes || []}
          events={detail?.events || []}
          tmsTimeline={detail?.tms_timeline || []}
        />
      </div>
    </div>
  );
}
