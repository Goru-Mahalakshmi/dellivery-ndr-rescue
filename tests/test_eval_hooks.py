"""Integration tests for exact eval hook contracts and ops auth/takeover."""
from unittest.mock import MagicMock

from backend.app import create_app


def _make_app(enable_eval=True):
    tms = MagicMock()
    tms.get_ndr_by_awb.return_value = {
        "awb": "DLVEVAL1",
        "ndr_id": "NDREVAL1",
        "brand": "Plum",
        "reason_code": "COD_NOT_READY",
        "cod_amount": 499,
        "customer": {"name": "Riya Sen", "phone": "9000011111", "preferred_language": "en"},
        "address": {"city": "Mumbai", "pincode": "400021"},
    }
    tms.switch_to_prepaid.return_value = {"idempotency_key": "abc", "response": {"ok": True}}
    tms.get_shipment.return_value = {"awb": "DLVEVAL1", "timeline": [{"status": "NDR"}]}
    app = create_app(
        overrides={
            "DATABASE_URL": "sqlite:///:memory:",
            "ENABLE_EVAL_HOOKS": enable_eval,
            "GROQ_API_KEY": "",
            "TESTING": True,
        },
        tms_client=tms,
    )
    return app, tms


def test_eval_hooks_disabled_return_404():
    app, _ = _make_app(enable_eval=False)
    client = app.test_client()
    r = client.post("/api/eval/conversations", json={"awb": "DLVEVAL1", "tms_api_key": "secret"})
    assert r.status_code == 404


def test_eval_hooks_exact_contract_and_sync_write():
    app, tms = _make_app(enable_eval=True)
    client = app.test_client()

    r1 = client.post("/api/eval/conversations", json={"awb": "DLVEVAL1", "tms_api_key": "tenant-key-1"})
    assert r1.status_code == 200
    data1 = r1.get_json()
    assert "conversation_id" in data1
    assert isinstance(data1["messages"], list) and "text" in data1["messages"][0]

    cid = data1["conversation_id"]
    r2 = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Send me a UPI link, I will pay now"})
    assert r2.status_code == 200
    assert tms.switch_to_prepaid.call_count == 0

    r3 = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Yes, correct"})
    assert r3.status_code == 200
    # Write MUST have finished before HTTP response returns
    assert tms.switch_to_prepaid.call_count == 1
    assert "text" in r3.get_json()["messages"][0]


def test_ops_auth_and_human_takeover_silences_bot():
    app, tms = _make_app(enable_eval=True)
    client = app.test_client()

    # Unauthenticated ops call fails
    assert client.get("/api/ops/conversations").status_code == 401

    login = client.post("/api/auth/login", json={"email": "ops@dellivery.local", "password": app.config["OPS_ADMIN_PASSWORD"]})
    assert login.status_code == 200
    token = login.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    cid = client.post("/api/eval/conversations", json={"awb": "DLVEVAL1", "tms_api_key": "k"}).get_json()["conversation_id"]
    assert client.post(f"/api/ops/conversations/{cid}/takeover", json={"taken_over": True}, headers=headers).status_code == 200

    # Bot stays completely silent during takeover
    resp = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Hello?"})
    assert resp.get_json()["messages"] == []
    assert tms.switch_to_prepaid.call_count == 0

    # Metrics endpoint works
    m = client.get("/api/ops/metrics", headers=headers).get_json()
    assert m["contacted"] == 1
