import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import ChatBubble from "../components/ChatBubble.jsx";

export default function CustomerChat({ convId }) {
  const [chat, setChat] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    const data = await api.getChat(convId);
    setChat(data);
  }

  useEffect(() => {
    load();
    const t = setInterval(load, 6000);
    return () => clearInterval(t);
  }, [convId]);

  async function send(e) {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    try {
      await api.sendChat(convId, text.trim());
      setText("");
      await load();
    } finally {
      setBusy(false);
    }
  }

  if (!chat) return <div className="empty-state">Loading chat...</div>;

  return (
    <div className="wa-wrapper">
      <div className="wa-topbar">
        <h2>{chat.brand} · Delivery Support</h2>
        <span>AWB {chat.awb} · {chat.taken_over ? "Live agent" : "Automated assistant"}</span>
      </div>
      <div className="chat-pane" style={{ flex: 1 }}>
        <div className="chat-messages">
          {chat.messages.map((m) => (
            <ChatBubble key={m.id} msg={m} />
          ))}
        </div>
        <form className="chat-input" onSubmit={send}>
          <input
            placeholder={chat.opt_out_flag ? "You have opted out of messages." : "Type a message..."}
            value={text}
            onChange={(e) => setText(e.target.value)}
            disabled={chat.opt_out_flag || busy}
          />
          <button type="submit" disabled={chat.opt_out_flag || busy}>Send</button>
        </form>
      </div>
    </div>
  );
}
