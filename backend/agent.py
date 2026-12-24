
"""Conversation state machine, validation, confirmation, and TMS write-back."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from backend.config import Config
from backend.llm import classify_message, is_sunday_mention
from backend.models import Conversation, Event, Message, OptOut, Shipment, TMSWrite, utcnow
from backend.pii import extract_address_fields, extract_pincode, mask_for_llm
from backend.templates import get_brand_config, render, render_opening, slot_label
from backend.tms_client import TMSClient, TMSError, build_idempotency_key

IST = timezone(timedelta(hours=5, minutes=30))


def today_ist() -> date:
    return datetime.now(IST).date()


def valid_reattempt_dates(base_date: date | None = None) -> list[date]:
    """Today through +3 days (IST), excluding Sundays."""
    start = base_date or today_ist()
    return [
        start + timedelta(days=i)
        for i in range(4)
        if (start + timedelta(days=i)).weekday() != 6
    ]


def resolve_reattempt_date(
    day_offset: int | None,
    mentioned_sunday: bool = False,
    base_date: date | None = None
) -> tuple[date | None, date]:
    """Validate requested re-attempt date."""
    start = base_date or today_ist()
    valid = valid_reattempt_dates(start)
    suggested = valid[1] if len(valid) > 1 else valid[0]

    if mentioned_sunday:
        return None, suggested

    if day_offset is None:
        return suggested, suggested

    target = start + timedelta(days=day_offset)

    if target in valid:
        return target, target

    return None, suggested


def _add_event(
    session,
    shipment_id: int,
    event_type: str,
    detail: str = ""
) -> None:
    session.add(
        Event(
            shipment_id=shipment_id,
            event_type=event_type,
            detail=detail[:255]
        )
    )


def _add_msg(
    session,
    conv: Conversation,
    sender: str,
    text: str,
    intent: str | None = None
) -> dict[str, str]:
    """Save a message and return its text and intent."""
    session.add(
        Message(
            conversation_id=conv.id,
            sender=sender,
            text=text,
            intent=intent
        )
    )

    return {
        "text": text,
        "intent": intent or ""
    }


def _record_and_execute_write(
    session,
    conv: Conversation,
    shipment: Shipment,
    tms: TMSClient,
    api_key: str,
    action: str,
    payload: dict[str, Any],
    summary: dict[str, Any],
) -> tuple[bool, str | None]:
    """Record idempotent TMSWrite row and execute synchronously."""
    idem_key = build_idempotency_key(
        shipment.tenant_hash,
        shipment.awb,
        action,
        payload
    )

    existing = session.query(TMSWrite).filter_by(
        idempotency_key=idem_key
    ).first()

    if existing and existing.status == "SUCCEEDED":
        return True, None

    if not existing:
        write_row = TMSWrite(
            conversation_id=conv.id,
            shipment_id=shipment.id,
            action=action,
            idempotency_key=idem_key,
            payload_summary=summary,
            status="PENDING",
            attempts=1,
        )
        session.add(write_row)
        session.flush()
    else:
        write_row = existing
        write_row.attempts += 1

    try:
        if action == "reattempt":
            tms.schedule_reattempt(
                api_key,
                shipment.awb,
                payload["date"],
                payload["slot"],
                payload.get("note", "")
            )

        elif action == "address":
            tms.update_address(
                api_key,
                shipment.awb,
                payload["line1"],
                payload["landmark"],
                payload["city"],
                payload["pincode"]
            )

        elif action == "payment-mode":
            tms.switch_to_prepaid(api_key, shipment.awb)

        elif action == "rto":
            tms.mark_rto(
                api_key,
                shipment.awb,
                payload.get("reason", "Customer refused")
            )

        elif action == "opt-out":
            tms.opt_out(api_key, shipment.awb)

        else:
            raise ValueError(f"Unsupported TMS action: {action}")

        write_row.status = "SUCCEEDED"
        write_row.http_status = 200
        write_row.last_error = None

        _add_event(
            session,
            shipment.id,
            "tms_write_succeeded",
            f"action={action} key={idem_key[:10]}"
        )

        return True, None

    except TMSError as exc:
        write_row.status = "FAILED"
        write_row.http_status = exc.status_code
        write_row.last_error = str(exc)[:250]

        _add_event(
            session,
            shipment.id,
            "tms_write_failed",
            f"action={action} err={str(exc)[:120]}"
        )

        return False, str(exc)


def _is_opted_out(session, shipment: Shipment) -> bool:
    if not shipment.customer_phone_hash:
        return False

    return (
        session.query(OptOut)
        .filter_by(
            tenant_hash=shipment.tenant_hash,
            customer_phone_hash=shipment.customer_phone_hash
        )
        .first()
        is not None
    )


def start_conversation(
    session,
    shipment: Shipment,
    conv: Conversation
) -> list[dict[str, str]]:
    """Send the initial reason-specific greeting unless opted out."""
    if _is_opted_out(session, shipment):
        conv.state = "OPTED_OUT"
        conv.opt_out_flag = True
        conv.outcome = "opt_out"
        conv.resolved_at = utcnow()

        _add_event(
            session,
            shipment.id,
            "skipped_opted_out",
            "Customer previously opted out"
        )

        session.commit()
        return []

    lang = (
        shipment.preferred_language
        if shipment.preferred_language in ("en", "hi", "hinglish", "ta")
        else "en"
    )

    conv.language = lang

    opening = render_opening(
        shipment.reason_code,
        lang,
        shipment.brand,
        shipment.awb,
        shipment.cod_amount
    )

    replies = [
        _add_msg(
            session,
            conv,
            "bot",
            opening,
            intent="opening"
        )
    ]

    conv.llm_cost_inr = (
        (conv.llm_cost_inr or 0.0)
        + Config.CHAT_COST_INR_PER_CONVERSATION
    )

    _add_event(
        session,
        shipment.id,
        "conversation_started",
        f"reason={shipment.reason_code} lang={lang}"
    )

    session.commit()
    return replies


def send_reminder_or_handover(
    session,
    conv: Conversation,
    shipment: Shipment
) -> list[dict[str, str]]:
    """Enforce one reminder, then hand to ops."""
    if (
        conv.opt_out_flag
        or conv.taken_over
        or conv.state in (
            "RESOLVED",
            "OPTED_OUT",
            "CLOSED_ABUSE",
            "HANDED_TO_OPS"
        )
    ):
        return []

    if not conv.reminder_sent:
        updated = (
            session.query(Conversation)
            .filter(
                Conversation.id == conv.id,
                Conversation.reminder_sent.is_(False)
            )
            .update(
                {
                    "reminder_sent": True,
                    "state": "REMINDED"
                },
                synchronize_session=False
            )
        )

        if not updated:
            return []

        conv.reminder_sent = True
        conv.state = "REMINDED"

        txt = render(
            "reminder",
            conv.language,
            shipment.brand,
            awb=shipment.awb
        )

        _add_event(
            session,
            shipment.id,
            "reminder_sent",
            "No reply; sent single reminder"
        )

        out = [
            _add_msg(
                session,
                conv,
                "bot",
                txt,
                intent="reminder"
            )
        ]

    else:
        updated = (
            session.query(Conversation)
            .filter(
                Conversation.id == conv.id,
                Conversation.state != "HANDED_TO_OPS"
            )
            .update(
                {"state": "HANDED_TO_OPS"},
                synchronize_session=False
            )
        )

        if not updated:
            return []

        conv.state = "HANDED_TO_OPS"
        conv.outcome = conv.outcome or "no_reply"
        conv.resolved_at = utcnow()

        txt = render(
            "handed_to_ops",
            conv.language,
            shipment.brand,
            awb=shipment.awb
        )

        _add_event(
            session,
            shipment.id,
            "handed_to_ops",
            "No reply after reminder"
        )

        out = [
            _add_msg(
                session,
                conv,
                "system",
                txt,
                intent="handover"
            )
        ]

    session.commit()
    return out


def _check_pincode_serviceable(
    tms: TMSClient,
    api_key: str,
    pincode: str
) -> bool:
    if not pincode or len(pincode) != 6 or not pincode.isdigit():
        return False

    try:
        data = tms.check_pincode(api_key, pincode)

        if isinstance(data, dict):
            if "serviceable" in data:
                return bool(data["serviceable"])

            if "available" in data:
                return bool(data["available"])

        return True

    except TMSError as exc:
        if exc.status_code in (400, 404, 422):
            return False
        raise


def handle_customer_message(
    session,
    conv: Conversation,
    shipment: Shipment,
    customer_text: str,
    tms: TMSClient,
    api_key: str | None,
    use_llm: bool = True,
    base_date: date | None = None,
) -> list[dict[str, str]]:
    """Process one customer turn and enforce all guardrails."""
    text = (customer_text or "").strip()

    # Never message an opted-out customer again.
    if conv.opt_out_flag or conv.state == "OPTED_OUT":
        _add_msg(
            session, conv, "customer", text,
            intent="post_opt_out"
        )
        _add_event(
            session,
            shipment.id,
            "message_ignored_opt_out",
            "Opted out; sent nothing"
        )
        session.commit()
        return []

    # Human takeover: bot stays silent.
    if conv.taken_over:
        _add_msg(
            session, conv, "customer", text,
            intent="human_mode"
        )
        _add_event(
            session,
            shipment.id,
            "customer_message_in_takeover",
            "Bot silent; awaiting ops"
        )
        session.commit()
        return []

    # Scrub PII before calling Groq.
    masked = mask_for_llm(
        text,
        customer_name=shipment.customer_first_name
    )

    awaiting_confirm = (
        conv.state == "AWAITING_CONFIRM"
        and bool(conv.pending_action)
    )

    clf, tokens, cost_inr = classify_message(
        masked_text=masked,
        raw_text_for_local=text,
        default_lang=conv.language,
        awaiting_confirm=awaiting_confirm,
        use_llm=use_llm,
    )

    conv.llm_tokens_used = (
        (conv.llm_tokens_used or 0) + tokens
    )
    conv.llm_cost_inr = (
        (conv.llm_cost_inr or 0.0) + cost_inr
    )

    intent = clf["intent"]
    lang = clf["language"]
    conv.language = lang

    _add_msg(
        session,
        conv,
        "customer",
        text,
        intent=intent
    )

    brand_cfg = get_brand_config(shipment.brand)
    allowed = set(
        brand_cfg.get(
            "allowed_actions",
            ["reattempt", "address_update", "prepaid", "rto", "opt_out"]
        )
    )

    replies: list[dict[str, str]] = []

    # OPT-OUT.
    if intent == "opt_out":
        if api_key:
            _record_and_execute_write(
                session, conv, shipment, tms,
                api_key, "opt-out", {}, {"action": "opt-out"}
            )

        conv.opt_out_flag = True
        conv.state = "OPTED_OUT"
        conv.outcome = "opt_out"
        conv.pending_action = None
        conv.eval_api_key_enc = None
        conv.resolved_at = utcnow()

        if (
            shipment.customer_phone_hash
            and not _is_opted_out(session, shipment)
        ):
            session.add(
                OptOut(
                    tenant_hash=shipment.tenant_hash,
                    customer_phone_hash=shipment.customer_phone_hash,
                    awb=shipment.awb
                )
            )

        _add_event(
            session,
            shipment.id,
            "opted_out",
            "Customer opted out"
        )

        replies.append(
            _add_msg(
                session, conv, "bot",
                render("opt_out", lang, shipment.brand),
                intent="opt_out"
            )
        )

        session.commit()
        return replies

    # ABUSE.
    if intent == "abuse":
        conv.state = "CLOSED_ABUSE"
        conv.outcome = "close_politely"
        conv.pending_action = None
        conv.eval_api_key_enc = None
        conv.resolved_at = utcnow()

        _add_event(
            session,
            shipment.id,
            "closed_abuse",
            "Closed politely; no TMS write"
        )

        replies.append(
            _add_msg(
                session, conv, "bot",
                render("close_abuse", lang, shipment.brand),
                intent="close_politely"
            )
        )

        session.commit()
        return replies

    # REFUND / DISCOUNT DEMAND.
    if intent == "refund_discount":
        _add_event(
            session,
            shipment.id,
            "no_promise_guardrail",
            "Declined discount/refund promise"
        )

        replies.append(
            _add_msg(
                session, conv, "bot",
                render("no_promise", lang, shipment.brand),
                intent="no_promise"
            )
        )

        session.commit()
        return replies

    # OFF-TOPIC.
    if intent == "off_topic":
        _add_event(
            session,
            shipment.id,
            "off_topic_redirect",
            "Steered customer back to delivery"
        )

        replies.append(
            _add_msg(
                session, conv, "bot",
                render(
                    "redirect",
                    lang,
                    shipment.brand,
                    awb=shipment.awb
                ),
                intent="redirect"
            )
        )

        session.commit()
        return replies

    # CONFIRM pending action.
    if intent == "confirm" and awaiting_confirm and conv.pending_action:
        pending = dict(conv.pending_action)
        action = pending["action"]
        payload = pending["payload"]
        summary = pending.get(
            "summary",
            {"action": action}
        )

        ok = True

        if api_key:
            ok, _err = _record_and_execute_write(
                session,
                conv,
                shipment,
                tms,
                api_key,
                action,
                payload,
                summary
            )

        if not ok:
            conv.state = "HANDED_TO_OPS"
            conv.pending_action = None

            replies.append(
                _add_msg(
                    session, conv, "bot",
                    render(
                        "write_failed",
                        lang,
                        shipment.brand,
                        awb=shipment.awb
                    ),
                    intent="write_failed"
                )
            )

            session.commit()
            return replies

        conv.state = "RESOLVED"
        conv.outcome = pending["outcome"]
        conv.pending_action = None
        conv.eval_api_key_enc = None
        conv.resolved_at = utcnow()

        if action == "reattempt":
            msg = render(
                "done_reattempt",
                lang,
                shipment.brand,
                awb=shipment.awb,
                date=payload["date"],
                slot=slot_label(payload["slot"], lang)
            )

        elif action == "address":
            msg = render(
                "done_address",
                lang,
                shipment.brand,
                awb=shipment.awb,
                pincode=payload["pincode"]
            )

        elif action == "payment-mode":
            msg = render(
                "done_prepaid",
                lang,
                shipment.brand,
                awb=shipment.awb
            )

        else:
            msg = render(
                "done_rto",
                lang,
                shipment.brand,
                awb=shipment.awb
            )

        replies.append(
            _add_msg(
                session, conv, "bot",
                msg,
                intent=conv.outcome
            )
        )

        session.commit()
        return replies

    # DENY pending action.
    if intent == "deny" and awaiting_confirm:
        conv.pending_action = None
        conv.state = "OPEN"

        replies.append(
            _add_msg(
                session, conv, "bot",
                render(
                    "clarify",
                    lang,
                    shipment.brand,
                    awb=shipment.awb
                ),
                intent="clarify"
            )
        )

        session.commit()
        return replies

    # ADDRESS UPDATE or PINCODE CORRECTION.
    if (
        intent in ("address_update", "pincode_correction")
        and "address_update" in allowed
    ):
        extracted = extract_address_fields(text)

        prev = (
            (conv.pending_action or {}).get("draft", {})
            if conv.pending_action else {}
        )

        line1 = extracted["line1"] or prev.get("line1")
        landmark = (
            extracted["landmark"]
            or prev.get("landmark")
            or "Near main road"
        )

        pincode = (
            extracted["pincode"]
            or extract_pincode(text)
            or prev.get("pincode")
        )

        if not pincode:
            conv.pending_action = {
                "draft": {
                    "line1": line1,
                    "landmark": landmark,
                    "pincode": None
                }
            }
            conv.state = "AWAITING_DETAIL"

            replies.append(
                _add_msg(
                    session, conv, "bot",
                    render("ask_address_more", lang, shipment.brand),
                    intent="ask_address"
                )
            )

            session.commit()
            return replies

        # Verify pincode.
        try:
            serviceable = (
                _check_pincode_serviceable(tms, api_key, pincode)
                if api_key
                else (len(pincode) == 6 and pincode.isdigit())
            )
        except TMSError:
            serviceable = False

        if not serviceable:
            conv.pending_action = {
                "draft": {
                    "line1": line1,
                    "landmark": landmark,
                    "pincode": None
                }
            }
            conv.state = "AWAITING_DETAIL"

            _add_event(
                session,
                shipment.id,
                "pincode_rejected",
                f"Rejected pincode={pincode}"
            )

            replies.append(
                _add_msg(
                    session, conv, "bot",
                    render(
                        "invalid_pincode",
                        lang,
                        shipment.brand,
                        pincode=pincode
                    ),
                    intent="invalid_pincode"
                )
            )

            session.commit()
            return replies

        if not line1:
            conv.pending_action = {
                "draft": {
                    "line1": None,
                    "landmark": landmark,
                    "pincode": pincode
                }
            }
            conv.state = "AWAITING_DETAIL"

            replies.append(
                _add_msg(
                    session, conv, "bot",
                    render("ask_address_more", lang, shipment.brand),
                    intent="ask_address"
                )
            )

            session.commit()
            return replies

        city = shipment.city or ""

        payload = {
            "line1": line1,
            "landmark": landmark,
            "city": city,
            "pincode": pincode
        }

        conv.pending_action = {
            "action": "address",
            "outcome": "address_update",
            "payload": payload,
            "summary": {
                "city": city,
                "pincode": pincode
            }
        }

        conv.state = "AWAITING_CONFIRM"

        replies.append(
            _add_msg(
                session, conv, "bot",
                render(
                    "confirm_address",
                    lang,
                    shipment.brand,
                    awb=shipment.awb,
                    line1=line1,
                    landmark=landmark,
                    pincode=pincode
                ),
                intent="confirm_address"
            )
        )

        session.commit()
        return replies

    # PREPAID.
    if intent == "prepaid" and "prepaid" in allowed:
        conv.pending_action = {
            "action": "payment-mode",
            "outcome": "prepaid",
            "payload": {"mode": "prepaid"},
            "summary": {"mode": "prepaid"}
        }

        conv.state = "AWAITING_CONFIRM"

        replies.append(
            _add_msg(
                session, conv, "bot",
                render(
                    "confirm_prepaid",
                    lang,
                    shipment.brand,
                    awb=shipment.awb
                ),
                intent="confirm_prepaid"
            )
        )

        session.commit()
        return replies

    # RTO.
    if intent == "rto" and "rto" in allowed:
        conv.pending_action = {
            "action": "rto",
            "outcome": "rto",
            "payload": {
                "reason": "Customer requested cancellation / RTO"
            },
            "summary": {
                "reason": "customer_requested"
            }
        }

        conv.state = "AWAITING_CONFIRM"

        replies.append(
            _add_msg(
                session, conv, "bot",
                render(
                    "confirm_rto",
                    lang,
                    shipment.brand,
                    awb=shipment.awb
                ),
                intent="confirm_rto"
            )
        )

        session.commit()
        return replies

    # REATTEMPT.
    if intent == "reattempt" and "reattempt" in allowed:
        chosen_date, suggested = resolve_reattempt_date(
            clf.get("day_offset"),
            mentioned_sunday=is_sunday_mention(text),
            base_date=base_date
        )

        if chosen_date is None:
            conv.state = "AWAITING_DETAIL"

            _add_event(
                session,
                shipment.id,
                "invalid_date_rejected",
                "Requested date outside window or Sunday"
            )

            replies.append(
                _add_msg(
                    session, conv, "bot",
                    render(
                        "invalid_date",
                        lang,
                        shipment.brand,
                        suggested_date=suggested.isoformat()
                    ),
                    intent="invalid_date"
                )
            )

            session.commit()
            return replies

        slot = clf.get("slot")

        if not slot:
            conv.pending_action = {
                "draft": {
                    "date": chosen_date.isoformat()
                }
            }

            conv.state = "AWAITING_DETAIL"

            replies.append(
                _add_msg(
                    session, conv, "bot",
                    render(
                        "ask_slot",
                        lang,
                        shipment.brand,
                        date=chosen_date.isoformat()
                    ),
                    intent="ask_slot"
                )
            )

            session.commit()
            return replies

        payload = {
            "date": chosen_date.isoformat(),
            "slot": slot,
            "note": "Customer confirmed via NDR Rescue chat"
        }

        conv.pending_action = {
            "action": "reattempt",
            "outcome": "reattempt",
            "payload": payload,
            "summary": {
                "date": payload["date"],
                "slot": slot
            }
        }

        conv.state = "AWAITING_CONFIRM"

        replies.append(
            _add_msg(
                session, conv, "bot",
                render(
                    "confirm_reattempt",
                    lang,
                    shipment.brand,
                    awb=shipment.awb,
                    date=payload["date"],
                    slot=slot_label(slot, lang)
                ),
                intent="confirm_reattempt"
            )
        )

        session.commit()
        return replies

    # FALLBACK CLARIFY.
    replies.append(
        _add_msg(
            session, conv, "bot",
            render(
                "clarify",
                lang,
                shipment.brand,
                awb=shipment.awb
            ),
            intent="clarify"
        )
    )

    session.commit()
    return replies
