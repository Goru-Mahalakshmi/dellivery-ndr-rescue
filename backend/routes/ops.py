"""Auth-protected Ops Console API routes."""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from backend.agent import send_reminder_or_handover
from backend.auth import authenticate, create_token, require_auth
from backend.db import get_session
from backend.metrics import compute_metrics
from backend.models import Conversation, Event, Message, Shipment
from backend.orchestrator import poll_open_ndrs, process_reminders
from backend.security import decrypt_secret
from backend.templates import load_brands
from backend.tms_client import TMSError

bp = Blueprint("ops", __name__)


def _serialize_conv_summary(c: Conversation) -> dict:
    s = c.shipment
    last_msg = c.messages[-1].text if c.messages else ""
    return {
        "id": c.id,
        "awb": s.awb,
        "brand": s.brand,
        "reason_code": s.reason_code,
        "city": s.city,
        "pincode": s.pincode,
        "cod_amount": s.cod_amount,
        "language": c.language,
        "state": c.state,
        "outcome": c.outcome,
        "taken_over": c.taken_over,
        "opt_out_flag": c.opt_out_flag,
        "reminder_sent": c.reminder_sent,
        "last_message": last_msg[:120],
        "message_count": len(c.messages),
        "llm_tokens_used": c.llm_tokens_used,
        "llm_cost_inr": round(float(c.llm_cost_inr or 0.0), 3),
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


@bp.post("/api/auth/login")
def login():
    body = request.get_json(silent=True) or {}
    user = authenticate(body.get("email", ""), body.get("password", ""))
    if not user:
        return jsonify({"error": "Invalid email or password"}), 401
    token = create_token(user)
    return jsonify(
        {
            "token": token,
            "user": {"id": user.id, "email": user.email, "name": user.name, "role": user.role},
        }
    )


@bp.get("/api/auth/me")
@require_auth
def me():
    u = g.current_user
    return jsonify({"id": u.id, "email": u.email, "name": u.name, "role": u.role})


@bp.get("/api/ops/conversations")
@require_auth
def list_conversations():
    session = get_session()
    q = session.query(Conversation).join(Shipment)
    state = request.args.get("state")
    reason_code = request.args.get("reason_code")
    language = request.args.get("language")
    brand = request.args.get("brand")
    outcome = request.args.get("outcome")
    search = (request.args.get("search") or "").strip()

    if state:
        q = q.filter(Conversation.state == state)
    if reason_code:
        q = q.filter(Shipment.reason_code == reason_code)
    if language:
        q = q.filter(Conversation.language == language)
    if brand:
        q = q.filter(Shipment.brand == brand)
    if outcome:
        q = q.filter(Conversation.outcome == outcome)
    if search:
        q = q.filter(Shipment.awb.ilike(f"%{search}%"))

    rows = q.order_by(Conversation.updated_at.desc()).limit(200).all()
    return jsonify({"conversations": [_serialize_conv_summary(c) for c in rows]})


@bp.get("/api/ops/conversations/<conv_id>")
@require_auth
def get_conversation_detail(conv_id: str):
    session = get_session()
    conv = session.get(Conversation, conv_id)
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404
    s = conv.shipment
    tms_timeline = []
    api_key = decrypt_secret(conv.eval_api_key_enc or "", current_app.config["APP_SECRET_KEY"]) or current_app.config.get("TMS_API_KEY")
    if api_key:
        try:
            shp = current_app.extensions["tms_client"].get_shipment(api_key, s.awb)
            tms_timeline = shp.get("timeline") or []
        except TMSError:
            tms_timeline = []

    return jsonify(
        {
            "conversation": _serialize_conv_summary(conv),
            "shipment": {
                "awb": s.awb,
                "ndr_id": s.ndr_id,
                "brand": s.brand,
                "reason_code": s.reason_code,
                "courier_remark": s.courier_remark,
                "attempt_no": s.attempt_no,
                "payment_mode": s.payment_mode,
                "cod_amount": s.cod_amount,
                "city": s.city,
                "pincode": s.pincode,
                "customer_masked": s.customer_name_masked,
                "source": s.source,
                "attempted_at": s.attempted_at,
            },
            "messages": [
                {
                    "id": m.id,
                    "sender": m.sender,
                    "text": m.text,
                    "intent": m.intent,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in conv.messages
            ],
            "writes": [
                {
                    "action": w.action,
                    "idempotency_key": w.idempotency_key[:12] + "...",
                    "payload_summary": w.payload_summary,
                    "status": w.status,
                    "http_status": w.http_status,
                    "attempts": w.attempts,
                    "last_error": w.last_error,
                    "created_at": w.created_at.isoformat() if w.created_at else None,
                }
                for w in conv.writes
            ],
            "events": [
                {
                    "event_type": e.event_type,
                    "detail": e.detail,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                }
                for e in s.events
            ],
            "tms_timeline": tms_timeline,
        }
    )


@bp.post("/api/ops/conversations/<conv_id>/takeover")
@require_auth
def toggle_takeover(conv_id: str):
    body = request.get_json(silent=True) or {}
    session = get_session()
    conv = session.get(Conversation, conv_id)
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404
    taken_over = bool(body.get("taken_over", True))
    conv.taken_over = taken_over
    conv.taken_over_by = g.current_user.id if taken_over else None
    session.add(
        Event(
            shipment_id=conv.shipment_id,
            event_type="human_takeover" if taken_over else "bot_resumed",
            detail=f"by={g.current_user.email}",
        )
    )
    session.commit()
    return jsonify({"id": conv.id, "taken_over": conv.taken_over})


@bp.post("/api/ops/conversations/<conv_id>/reply")
@require_auth
def ops_reply(conv_id: str):
    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text is required"}), 400
    session = get_session()
    conv = session.get(Conversation, conv_id)
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404
    if conv.opt_out_flag:
        return jsonify({"error": "Customer opted out; cannot send messages"}), 409
    conv.taken_over = True
    conv.taken_over_by = g.current_user.id
    msg = Message(conversation_id=conv.id, sender="ops", text=text, intent="ops_manual")
    session.add(msg)
    session.add(Event(shipment_id=conv.shipment_id, event_type="ops_reply_sent", detail=f"by={g.current_user.email}"))
    session.commit()
    return jsonify({"id": msg.id, "sender": "ops", "text": msg.text})


@bp.post("/api/ops/conversations/<conv_id>/remind")
@require_auth
def ops_remind(conv_id: str):
    session = get_session()
    conv = session.get(Conversation, conv_id)
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404
    out = send_reminder_or_handover(session, conv, conv.shipment)
    return jsonify({"state": conv.state, "messages": out})


@bp.get("/api/ops/metrics")
@require_auth
def get_metrics():
    session = get_session()
    convs = session.query(Conversation).all()
    return jsonify(compute_metrics(convs))


@bp.get("/api/ops/brands")
@require_auth
def get_brands():
    brands = [k for k in load_brands().keys() if k != "default"]
    return jsonify({"brands": sorted(brands)})


@bp.post("/api/ops/poll")
@require_auth
def trigger_poll():
    body = request.get_json(silent=True) or {}
    api_key = (body.get("tms_api_key") or current_app.config.get("TMS_API_KEY") or "").strip()
    if not api_key:
        return jsonify({"error": "TMS_API_KEY not configured"}), 400
    max_pages = min(int(body.get("max_pages", 1)), 5)
    session = get_session()
    try:
        result = poll_open_ndrs(session, current_app.extensions["tms_client"], api_key, max_pages=max_pages)
    except TMSError as exc:
        return jsonify({"error": str(exc)}), 502
    reminded = process_reminders(session, idle_minutes=30)
    result["reminders_processed"] = reminded
    return jsonify(result)
