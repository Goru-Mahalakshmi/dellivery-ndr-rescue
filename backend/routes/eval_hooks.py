"""Exact evaluation hooks required by the hiring challenge (gated by ENABLE_EVAL_HOOKS)."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.agent import handle_customer_message
from backend.db import get_session
from backend.models import Conversation
from backend.orchestrator import ensure_conversation, upsert_shipment_from_ndr
from backend.security import decrypt_secret, encrypt_secret
from backend.tms_client import TMSError

bp = Blueprint("eval_hooks", __name__)


def _eval_enabled() -> bool:
    return bool(current_app.config.get("ENABLE_EVAL_HOOKS"))


@bp.post("/api/eval/conversations")
def eval_create_conversation():
    if not _eval_enabled():
        return jsonify({"error": "Eval hooks disabled"}), 404

    body = request.get_json(silent=True) or {}
    awb = (body.get("awb") or "").strip()
    tms_api_key = (body.get("tms_api_key") or "").strip()
    if not awb or not tms_api_key:
        return jsonify({"error": "awb and tms_api_key are required"}), 400

    # Never log tms_api_key!
    tms = current_app.extensions["tms_client"]
    try:
        ndr = tms.get_ndr_by_awb(tms_api_key, awb)
    except TMSError as exc:
        return jsonify({"error": f"TMS lookup failed: {exc}"}), 502

    if not ndr:
        # Try shipment endpoint as fallback
        try:
            shp = tms.get_shipment(tms_api_key, awb)
            ndr = shp if shp.get("awb") else None
        except TMSError:
            ndr = None

    if not ndr:
        return jsonify({"error": f"NDR not found for AWB {awb}"}), 404

    if "awb" not in ndr:
        ndr["awb"] = awb

    session = get_session()
    shipment = upsert_shipment_from_ndr(session, tms_api_key, ndr, source="eval")
    enc_key = encrypt_secret(tms_api_key, current_app.config["APP_SECRET_KEY"])
    conv, replies = ensure_conversation(session, shipment, eval_api_key_enc=enc_key)

    if not replies:
        # Return existing bot messages if conversation already existed
        replies = [{"text": m.text} for m in conv.messages if m.sender == "bot"][:1]

    return jsonify({"conversation_id": conv.id, "messages": replies}), 200


@bp.post("/api/eval/conversations/<conv_id>/messages")
def eval_send_message(conv_id: str):
    if not _eval_enabled():
        return jsonify({"error": "Eval hooks disabled"}), 404

    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text is required"}), 400

    session = get_session()
    conv = session.get(Conversation, conv_id)
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404

    api_key = decrypt_secret(conv.eval_api_key_enc or "", current_app.config["APP_SECRET_KEY"])
    tms = current_app.extensions["tms_client"]
    # Synchronous execution guarantees any TMS write completes BEFORE returning
    replies = handle_customer_message(
        session=session,
        conv=conv,
        shipment=conv.shipment,
        customer_text=text,
        tms=tms,
        api_key=api_key,
        use_llm=True,
    )
    return jsonify({"messages": replies}), 200
