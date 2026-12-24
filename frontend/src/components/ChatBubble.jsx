import React from "react";

export default function ChatBubble({ msg }) {
  const senderLabel =
    msg.sender === "bot" ? "Bot" : msg.sender === "ops" ? "Ops Agent" : msg.sender === "system" ? "System" : "Customer";
  const time = msg.created_at
    ? new Date(msg.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : "";
  return (
    <div className={`bubble ${msg.sender}`}>
      <div>{msg.text}</div>
      <div className="bubble-meta">
        {senderLabel}
        {msg.intent ? ` · ${msg.intent}` : ""}
        {time ? ` · ${time}` : ""}
      </div>
    </div>
  );
}
