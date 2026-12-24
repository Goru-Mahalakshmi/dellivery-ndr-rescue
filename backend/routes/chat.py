"""Public customer WhatsApp-style web chat routes."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.agent import handle_customer_message
from backend.db import get_session
from backend.models import Conversation
from backend.security import decrypt_secret

bp = Blueprint("chat", __name__)


@bp.get("/api/chat/<conv_id>")
def get_chat(conv_id: str):
    session = get_session()
    conv = session.get(Conversation, conv_id)
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404
    s = conv.shipment
    return jsonify(
        {
            "conversation_id": conv.id,
            "awb": s.awb,
            "brand": s.brand,
            "reason_code": s.reason_code,
            "language": conv.language,
            "state": conv.state,
            "outcome": conv.outcome,
            "taken_over": conv.taken_over,
            "opt_out_flag": conv.opt_out_flag,
            "messages": [
                {
                    "id": m.id,
                    "sender": m.sender,
                    "text": m.text,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in conv.messages
            ],
        }
    )


@bp.post("/api/chat/<conv_id>/messages")
def post_chat_message(conv_id: str):
    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text is required"}), 400
    session = get_session()
    conv = session.get(Conversation, conv_id)
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404

    api_key = decrypt_secret(conv.eval_api_key_enc or "", current_app.config["APP_SECRET_KEY"]) or current_app.config.get("TMS_API_KEY") or None
    tms = current_app.extensions["tms_client"]
    replies = handle_customer_message(
        session=session,
        conv=conv,
        shipment=conv.shipment,
        customer_text=text,
        tms=tms,
        api_key=api_key,
        use_llm=True,
    )
    return jsonify({"messages": replies, "state": conv.state, "outcome": conv.outcome})
