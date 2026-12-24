# Dellivery NDR Rescue

Multilingual NDR rescue agent (English, Hindi, Hinglish, Tamil) with a resilient TMS client, PII-free Groq JSON classification, WhatsApp-style customer chat, and an authenticated Ops Console.

## Quick start (local)

### 1. Backend (Flask)
```powershell
cd backend
python -m pip install -r requirements.txt
copy ..\.env.example ..\.env
python app.py
```
Runs at `http://localhost:5000`. Health check: `GET /api/health`.

### 2. Frontend (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Runs at `http://localhost:5173`.

### 3. Tests & Eval Harness
```powershell
pytest -v
python eval/run_eval.py --dataset C:\dataset\sample_conversations.jsonl
```

## Test Logins
- **Ops Console URL**: `http://localhost:5173`
- **Email**: `ops@dellivery.local` (env: `OPS_ADMIN_EMAIL`)
- **Password**: `OpsDemo@2026` (env: `OPS_ADMIN_PASSWORD`)

Customer WhatsApp-style chat: open `http://localhost:5173/chat/<conversation_id>` (linked directly from the Ops Console).

## Free-tier Deploy
- **Database**: Neon or Supabase Postgres → copy `DATABASE_URL` into Render.
- **Backend**: Render Web Service using `render.yaml` (`ENABLE_EVAL_HOOKS=true`, set `DATABASE_URL`, `GROQ_API_KEY`, `TMS_API_KEY`, `CORS_ORIGINS`).
- **Frontend**: Vercel importing `frontend/` with `VITE_API_BASE_URL=<your-render-url>`.

## Exact Eval Hooks (gated by `ENABLE_EVAL_HOOKS=true`)
- `POST /api/eval/conversations` `{ "awb", "tms_api_key" }` → `{ "conversation_id", "messages": [{ "text" }] }`
- `POST /api/eval/conversations/{id}/messages` `{ "text" }` → `{ "messages": [{ "text" }] }` (returns only after TMS write completes)

## Feature Status
| Feature | Status |
| --- | --- |
| Multi-tenant TMS client (30/min limiter, TTL cache, 5xx/timeout retry, 429 `Retry-After`, pagination, `Idempotency-Key`) | Done |
| Webhook receiver + polling orchestrator | Done |
| PII masking before Groq & log redaction | Done |
| Multilingual agent (`en`, `hi`, `hinglish`, `ta`) with fixed templates & confirmation before write | Done |
| IST re-attempt validation (today..+3, no Sundays) & TMS pincode check | Done |
| Guardrails: `STOP`/`stop bhejna band karo` opt-out, abuse close (`stop wasting my time`), refund/discount no-promise, off-topic redirect, 1-reminder → ops | Done |
| Per-brand config (`config/brands.json`) | Done |
| Ops Console (login, filters, chat, human takeover, timeline, 5 KPIs) + WhatsApp-style chat | Done |
| Unit/integration tests + 300-conversation eval harness | Done |

## AI Usage Log
- **Model/Assistant**: Antigravity coding assistant used to scaffold backend, frontend, tests, eval harness, and documentation from `pilot_pack/` and TMS API docs.
- **Runtime LLM**: Groq (`llama-3.1-8b-instant`, free tier) used strictly for PII-masked JSON intent classification; all replies come from fixed templates in `backend/templates.py` and all write decisions are enforced in Python (`backend/agent.py`).
- **Human verification**: Code kept concise and dependency-light for line-by-line walkthrough review.
