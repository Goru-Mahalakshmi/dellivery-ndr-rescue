# Discovery Memo — Dellivery NDR Rescue Pilot

**Prepared for:** Ritu Malhotra (Head of Last-Mile Ops), Karan (TMS), Fatima (NDR Desk)

## 1. Current State & Problem
- ~18% of COD shipments fail on the first attempt; the 40-person Gurugram desk reaches ~35% via spreadsheet calling, often after the courier has already marked RTO.
- Each RTO costs brands ₹150–₹200 in two-way freight; pilot goal is to cut RTO from 31% to <24%, raise re-attempt success >70%, and achieve median resolution <2 hours at <₹10 per rescued shipment.

## 2. Requirements Extracted from Brief & Kick-off
- **Channels & Languages**: Reach customers within 30 minutes of NDR on chat in English, Hindi (Devanagari), Hinglish (Roman), and Tamil.
- **Core Resolutions**: Re-attempt scheduling (today..+3 days IST, no Sundays, morning/afternoon/evening), corrected address (house number, landmark, serviceable 6-digit pincode), COD→prepaid payment link, and RTO (without arguing).
- **TMS Reality**: Legacy 30 req/min limit per API key, flaky 5xx responses, paginated `/v1/ndr` (50/page), webhooks that occasionally drop events (so polling runs alongside webhooks), and non-idempotent retries causing duplicate courier runs unless `Idempotency-Key` is sent.
- **Compliance & Brand Guardrails**: Zero raw phone numbers/names/addresses sent to third-party AI or logs; honour `STOP` / `stop bhejna band karo` permanently while treating `"stop wasting my time"` as abuse (polite close, no write); never promise refunds, discounts, or free delivery; 1 reminder only on no-reply, then hand over to ops.

## 3. Data Observations (`ndr_events.jsonl` & `sample_conversations.jsonl`)
- 2,000 NDR events span 5 `reason_code` values (`CUSTOMER_NOT_REACHABLE`, `FUTURE_DELIVERY_REQUESTED`, `ADDRESS_ISSUE`, `COD_NOT_READY`, `CUSTOMER_REFUSED`) across 10 D2C brands (`Wakefit`, `Plum`, `boAt`, `Sugar Cosmetics`, `Mamaearth`, `Bewakoof`, `Lenskart Lite`, `Bombay Shaving Co`, `Snitch`, `The Souled Store`).
- `preferred_language` is often `null`, so the bot must adapt dynamically from the customer's first reply.
- In `sample_conversations.jsonl` (300 cases), invalid address turns frequently contain 5-digit truncated pincodes (e.g., `41102`, `11001`, `64101`) corrected on turn 2 before confirmation on turn 3.

## 4. Risks & Mitigations
| Risk | Mitigation |
| --- | --- |
| Double-booked re-attempts during TMS flakiness | Deterministic `Idempotency-Key` (`sha256(tenant+awb+action+payload)`) persisted in `tms_writes` and reused on retries. |
| PII leakage to LLM or logs | Local Python extraction + masking before Groq; log redaction filter; phone numbers stored only as salted SHA-256 hashes in `opt_outs`. |
| Unauthorised discount/refund promises | LLM returns intent JSON only; replies come exclusively from fixed templates; no-promise guardrail blocks discounts. |
| Cost exceeding ₹10/rescued shipment | Safety/intent fast-path skips LLM where deterministic; masked compact prompts on Groq keep total cost well under ₹1/conversation. |

## 5. Pilot Open Questions
1. Should we expose a per-brand RTO reason list to distinguish "never ordered" vs "no longer needed" for fraud tracking?
2. After the 4-week pilot, do brands want direct WhatsApp Business API (BSP) webhook integration replacing the web-chat link?
3. What is the exact SLA cutoff for sending the single reminder (currently configurable; default 30 min)?
