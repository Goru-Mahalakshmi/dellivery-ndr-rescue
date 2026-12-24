"""Ingestion & orchestration: polling, webhooks, and single-reminder sweep."""
from __future__ import annotations

from datetime import timedelta

from backend.agent import send_reminder_or_handover, start_conversation
from backend.models import Conversation, Event, Shipment, utcnow
from backend.security import phone_hash, tenant_hash
from backend.tms_client import TMSClient


def upsert_shipment_from_ndr(session, api_key: str, ndr: dict, source: str = "poll") -> Shipment:
    """Create or update a Shipment row without storing raw phone numbers."""
    awb = ndr["awb"]
    t_hash = tenant_hash(api_key)
    customer = ndr.get("customer") or {}
    address = ndr.get("address") or {}
    name = (customer.get("name") or "").strip()
    first_name = name.split()[0] if name else None
    masked_name = f"{first_name[0]}***" if first_name else "Customer"
    p_hash = phone_hash(customer.get("phone", "")) if customer.get("phone") else ""

    shipment = session.query(Shipment).filter_by(tenant_hash=t_hash, awb=awb).first()
    if not shipment:
        shipment = Shipment(tenant_hash=t_hash, awb=awb, source=source)
        session.add(shipment)

    shipment.ndr_id = ndr.get("ndr_id") or shipment.ndr_id
    shipment.brand = ndr.get("brand") or shipment.brand or "default"
    shipment.reason_code = ndr.get("reason_code") or shipment.reason_code or "CUSTOMER_NOT_REACHABLE"
    shipment.courier_remark = ndr.get("courier_remark") or shipment.courier_remark
    shipment.attempt_no = int(ndr.get("attempt_no") or shipment.attempt_no or 1)
    shipment.payment_mode = ndr.get("payment_mode") or shipment.payment_mode or "COD"
    shipment.cod_amount = int(ndr.get("cod_amount") or shipment.cod_amount or 0)
    shipment.city = address.get("city") or shipment.city or ""
    shipment.pincode = address.get("pincode") or shipment.pincode or ""
    shipment.preferred_language = customer.get("preferred_language") or shipment.preferred_language
    shipment.customer_first_name = first_name or shipment.customer_first_name
    shipment.customer_name_masked = masked_name
    if p_hash:
        shipment.customer_phone_hash = p_hash
    shipment.attempted_at = ndr.get("attempted_at") or shipment.attempted_at
    session.flush()
    session.add(Event(shipment_id=shipment.id, event_type=f"ndr_{source}", detail=f"reason={shipment.reason_code}"))
    session.commit()
    return shipment


def ensure_conversation(session, shipment: Shipment, eval_api_key_enc: str | None = None) -> tuple[Conversation, list[dict[str, str]]]:
    """Return existing active conversation or start a new one with a reason-specific opening."""
    conv = session.query(Conversation).filter_by(shipment_id=shipment.id).order_by(Conversation.created_at.desc()).first()
    if conv:
        if eval_api_key_enc:
            conv.eval_api_key_enc = eval_api_key_enc
            session.commit()
        return conv, []
    conv = Conversation(shipment_id=shipment.id, eval_api_key_enc=eval_api_key_enc)
    session.add(conv)
    session.flush()
    replies = start_conversation(session, shipment, conv)
    return conv, replies


def poll_open_ndrs(session, tms: TMSClient, api_key: str, max_pages: int = 2) -> dict[str, int]:
    """Poll TMS paginated NDR feed and open conversations for new AWBs."""
    ndrs = tms.list_ndrs(api_key, status="open", per_page=50, max_pages=max_pages)
    created = 0
    for ndr in ndrs:
        if not ndr.get("awb"):
            continue
        shipment = upsert_shipment_from_ndr(session, api_key, ndr, source="poll")
        existing = session.query(Conversation).filter_by(shipment_id=shipment.id).first()
        if not existing:
            ensure_conversation(session, shipment)
            created += 1
    return {"polled": len(ndrs), "conversations_created": created}


def process_reminders(session, idle_minutes: int = 30) -> int:
    """Send 1 reminder for unanswered chats; hand to ops on second sweep."""
    cutoff = utcnow() - timedelta(minutes=idle_minutes)
    candidates = (
        session.query(Conversation)
        .filter(
            Conversation.state.in_(["OPEN", "AWAITING_DETAIL", "AWAITING_CONFIRM", "REMINDED"]),
            Conversation.taken_over.is_(False),
            Conversation.opt_out_flag.is_(False),
            Conversation.updated_at <= cutoff,
        )
        .all()
    )
    acted = 0
    for conv in candidates:
        out = send_reminder_or_handover(session, conv, conv.shipment)
        if out:
            acted += 1
    return acted
