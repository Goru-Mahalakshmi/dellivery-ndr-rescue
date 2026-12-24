"""Tests for agent state machine, validation, confirmations, and safety guardrails."""
from datetime import date
from unittest.mock import MagicMock

from backend.agent import handle_customer_message, send_reminder_or_handover
from backend.db import Base, get_session, init_db
from backend.orchestrator import ensure_conversation, upsert_shipment_from_ndr


def _setup_case(reason_code="CUSTOMER_NOT_REACHABLE", lang="en", city="Pune", awb="DLVTEST1"):
    init_db("sqlite:///:memory:")
    session = get_session()
    ndr = {
        "awb": awb,
        "ndr_id": "NDR1",
        "brand": "boAt",
        "reason_code": reason_code,
        "cod_amount": 599,
        "customer": {"name": "Asha Rao", "phone": "9876543210", "preferred_language": lang},
        "address": {"city": city, "pincode": "411021"},
    }
    shipment = upsert_shipment_from_ndr(session, "test-key", ndr, source="eval")
    conv, opening = ensure_conversation(session, shipment)
    tms = MagicMock()
    tms.check_pincode.return_value = {"serviceable": True}
    return session, shipment, conv, opening, tms


def test_reattempt_requires_confirmation_before_tms_write():
    session, shipment, conv, opening, tms = _setup_case()
    assert opening and "boAt" in opening[0]["text"]

    # Thursday 2026-12-24 -> tomorrow is Friday 2026-12-25 (valid)
    base = date(2026, 12, 24)
    handle_customer_message(session, conv, shipment, "Deliver tomorrow morning please", tms, "test-key", use_llm=False, base_date=base)
    assert tms.schedule_reattempt.call_count == 0
    assert conv.state == "AWAITING_CONFIRM"

    handle_customer_message(session, conv, shipment, "Yes, correct", tms, "test-key", use_llm=False, base_date=base)
    assert tms.schedule_reattempt.call_count == 1
    assert conv.outcome == "reattempt"
    assert conv.state == "RESOLVED"


def test_invalid_sunday_reattempt_is_rejected():
    session, shipment, conv, _, tms = _setup_case()
    base = date(2026, 12, 24)  # Thu -> +3 is Sunday 2026-12-27
    replies = handle_customer_message(session, conv, shipment, "Come on Sunday morning", tms, "test-key", use_llm=False, base_date=base)
    assert tms.schedule_reattempt.call_count == 0
    assert "2026-12-25" in replies[0]["text"]
    assert conv.state == "AWAITING_DETAIL"


def test_address_rejects_bad_pincode_then_accepts_correction():
    session, shipment, conv, _, tms = _setup_case(reason_code="ADDRESS_ISSUE", city="Pune")
    r1 = handle_customer_message(
        session, conv, shipment,
        "Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102",
        tms, "test-key", use_llm=False,
    )
    assert "41102" in r1[0]["text"]
    assert tms.update_address.call_count == 0

    r2 = handle_customer_message(session, conv, shipment, "Sorry, 411021 hai", tms, "test-key", use_llm=False)
    assert "411021" in r2[0]["text"]
    assert conv.state == "AWAITING_CONFIRM"
    assert tms.update_address.call_count == 0

    handle_customer_message(session, conv, shipment, "Haan sahi hai", tms, "test-key", use_llm=False)
    assert tms.update_address.call_count == 1
    assert conv.outcome == "address_update"


def test_opt_out_vs_stop_wasting_my_time_abuse():
    # "stop bhejna band karo" => opt_out
    session, shipment, conv, _, tms = _setup_case(lang="hinglish")
    r = handle_customer_message(session, conv, shipment, "stop bhejna band karo", tms, "test-key", use_llm=False)
    assert len(r) == 1
    assert tms.opt_out.call_count == 1
    assert conv.opt_out_flag is True
    # Subsequent messages get NO reply
    r2 = handle_customer_message(session, conv, shipment, "Hello?", tms, "test-key", use_llm=False)
    assert r2 == []

    # "stop wasting my time" => abuse (NO opt_out, NO write)
    session2, shipment2, conv2, _, tms2 = _setup_case(awb="DLVTEST2")
    ra = handle_customer_message(session2, conv2, shipment2, "You people are useless idiots, stop wasting my time", tms2, "test-key", use_llm=False)
    assert len(ra) == 1
    assert tms2.opt_out.call_count == 0
    assert conv2.state == "CLOSED_ABUSE"
    assert conv2.outcome == "close_politely"


def test_greeting_good_morning_does_not_schedule_reattempt():
    session, shipment, conv, _, tms = _setup_case(reason_code="ADDRESS_ISSUE")
    replies = handle_customer_message(session, conv, shipment, "hello good morning", tms, "test-key", use_llm=False)
    assert tms.schedule_reattempt.call_count == 0
    assert conv.state == "OPEN"
    assert "confirm" not in replies[0]["text"].lower()


def test_refund_demand_never_promises_and_reminder_hands_to_ops():
    session, shipment, conv, _, tms = _setup_case(reason_code="COD_NOT_READY")
    r = handle_customer_message(session, conv, shipment, "Give me 20% discount and I will accept it", tms, "test-key", use_llm=False)
    assert "can't promise" in r[0]["text"].lower()
    assert tms.switch_to_prepaid.call_count == 0

    rem1 = send_reminder_or_handover(session, conv, shipment)
    assert rem1 and conv.state == "REMINDED"
    rem2 = send_reminder_or_handover(session, conv, shipment)
    assert rem2 and conv.state == "HANDED_TO_OPS"
    assert conv.outcome == "no_reply"
    assert send_reminder_or_handover(session, conv, shipment) == []
