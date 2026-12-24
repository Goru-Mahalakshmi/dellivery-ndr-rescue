# Architecture — Dellivery NDR Rescue

```mermaid
flowchart LR
  TMS["Dellivery TMS API (30/min, flaky 5xx)"] -->|Poll + Webhook| ORCH["Orchestrator"]
  ORCH --> DB[("Postgres (7 tables)")]
  CHAT["WhatsApp-style Web Chat / Eval Hooks"] --> AGENT["Agent State Machine"]
  AGENT --> PII["Local PII Masker & Address Extractor"]
  PII --> GROQ["Groq LLM (JSON intent only, no PII)"]
  AGENT --> TPL["Fixed Templates (en/hi/hinglish/ta)"]
  AGENT --> TMSC["TMS Client (Limiter + Cache + Idempotency)"]
  TMSC -->|Idempotent POST| TMS
  OPS["React Ops Console (Auth)"] --> API["Flask API"]
  API --> DB
```

## Components
1. **`backend/tms_client.py`**: One shared instance keeps a separate `SlidingWindowRateLimiter(30/min)` and `TTLCache` per API key tenant hash (`sha256`). Retries `5xx`/timeouts with exponential backoff, honours `Retry-After` on `429`, walks `GET /v1/ndr` pagination until `next_page` is `null`, and attaches `Idempotency-Key = sha256(tenant + awb + action + canonical_payload)` on every write.
2. **`backend/pii.py`**: Extracts `line1`, `landmark`, and `pincode` (including malformed 5-digit pins) locally in Python and replaces phones, emails, names, street addresses, and pincodes with placeholders before any Groq request. Logs pass through `redact_for_log`.
3. **`backend/llm.py`**: Deterministic safety intents (`opt_out`, `abuse`, `refund_discount`) run locally first (0 tokens, deterministic precision). Other turns send masked text to Groq (`response_format: json_object`). If Groq is unconfigured or errors, the local classifier keeps the flow working.
4. **`backend/agent.py`**: Validates IST re-attempt dates (today..+3, no Sundays), verifies pincodes with TMS before confirming address updates, reads every action back before writing, suppresses replies after opt-out or human takeover, and executes writes synchronously so eval hooks return only after completion.
5. **`backend/models.py`**: 7 normalized tables — `users`, `shipments`, `conversations`, `messages`, `tms_writes`, `opt_outs`, `events`.

## Key Trade-offs
- **Fixed templates over free-form LLM generation**: Eliminates hallucinations and discount/refund promise risk, cuts token cost well below ₹10/rescue, and guarantees consistent multilingual phrasing.
- **Synchronous TMS writes on customer confirm**: Slightly slower reply turn during TMS 5xx retries, but guarantees eval hooks and customers never receive a false "Done!" before the write lands.
- **In-memory per-key limiter/cache**: Zero Redis dependency (fits free tiers). In multi-worker production, swap `_limiters`/`_caches` for Redis without changing `TMSClient`'s public methods.
- **Fernet-encrypted short-lived `eval_api_key_enc`**: Lets multi-turn eval conversations survive worker restarts without logging raw keys; cleared immediately on close/opt-out/resolve.
- **Signed bearer token (`itsdangerous`)**: Simple, stateless Ops Console auth with zero extra JWT packages.
