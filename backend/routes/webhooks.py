"""TMS webhook receiver for ndr.created events (runs alongside polling)."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.db import get_session
from backend.orchestrator import ensure_conversation, upsert_shipment_from_ndr

bp = Blueprint("webhooks", __name__)


@bp.post("/api/webhooks/tms")
def tms_webhook():
    body = request.get_json(silent=True) or {}
    expected_secret = current_app.config.get("TMS_WEBHOOK_SECRET", "")
    if expected_secret:
        got = request.headers.get("X-Webhook-Secret", "")
        if got != expected_secret:
            return jsonify({"error": "Invalid webhook signature"}), 401

    ndr = body.get("data") or body.get("ndr") or body
    if not ndr.get("awb"):
        return jsonify({"status": "ignored", "reason": "missing awb"}), 200

    api_key = current_app.config.get("TMS_API_KEY", "") or "webhook-default"
    session = get_session()
    shipment = upsert_shipment_from_ndr(session, api_key, ndr, source="webhook")
    conv, _ = ensure_conversation(session, shipment)
    return jsonify({"status": "accepted", "conversation_id": conv.id}), 200
